/**
 * Agent runner：主行程裡的單 agent 迴圈
 *
 * 流程：
 *   1. 建構 system prompt（role + 啟用的 skills + 專案 context）
 *   2. 串流呼叫 Ollama，帶上 tools 清單
 *      - 邊讀 NDJSON chunk 邊 emit assistant_delta
 *      - tool_calls 通常會在最後一個 chunk 一次給齊
 *   3. 若 LLM 回 tool_calls → 執行對應 tool → 把結果當 role:"tool" 塞回 messages → 回到 2
 *   4. 若 LLM 回 content（沒 tool_calls） → 結束
 */
import { type BrowserWindow } from "electron";
import { randomUUID } from "node:crypto";
import { TOOLS, findTool, toolsForOllama } from "./tools";
import { getActiveSkills } from "./skills";

// ---- 後端型別 ----
interface UIToolCall {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  status: "pending" | "running" | "done" | "error";
  result?: unknown;
  error?: string;
}

interface OllamaToolCall {
  function: { name: string; arguments: Record<string, unknown> };
}

interface OllamaMessage {
  role: "system" | "user" | "assistant" | "tool";
  content: string;
  tool_calls?: OllamaToolCall[];
}

export interface UIMessage {
  role: "user" | "assistant" | "tool" | "system";
  content: string;
  toolCalls?: UIToolCall[];
  toolCallId?: string;
  toolName?: string;
}

export interface RunRequest {
  model: string;
  host: string;
  userMessage: string;
  history: UIMessage[];
  projectPath: string | null;
}

export type AgentEvent =
  | { type: "assistant_start" }
  | { type: "assistant_delta"; content: string }
  | { type: "assistant_tool_calls"; toolCalls: UIToolCall[] }
  | { type: "assistant_end" }
  | { type: "tool_call_start"; id: string; name: string; arguments: Record<string, unknown> }
  | { type: "tool_call_end"; id: string; result: unknown }
  | { type: "tool_call_error"; id: string; error: string }
  | { type: "ask_user_request"; id: string; question: string; options?: string[] }
  | { type: "done" }
  | { type: "error"; message: string };

const MAX_ITERATIONS = 10;
const AGENT_EVENT_CHANNEL = "agent:event";
const MAX_TOOL_RESULT_CHARS = 3500; // 餵回 LLM 的 tool result 超過就截斷

export async function runAgent(win: BrowserWindow, req: RunRequest): Promise<void> {
  const emit = (ev: AgentEvent) => {
    if (!win.isDestroyed()) win.webContents.send(AGENT_EVENT_CHANNEL, ev);
  };

  try {
    const messages = buildInitialMessages(req);

    for (let iter = 0; iter < MAX_ITERATIONS; iter++) {
      emit({ type: "assistant_start" });

      // 串流取得這一輪的 assistant 回覆
      const { content, toolCalls } = await streamOllama(
        req.host,
        req.model,
        messages,
        (delta) => emit({ type: "assistant_delta", content: delta }),
      );

      // 給 tool_calls 產 UI 追蹤 ID
      const uiToolCalls = (toolCalls ?? []).map<UIToolCall>((tc) => ({
        id: randomUUID(),
        name: tc.function.name,
        arguments: tc.function.arguments ?? {},
        status: "pending",
      }));

      if (uiToolCalls.length) {
        emit({ type: "assistant_tool_calls", toolCalls: uiToolCalls });
      }
      emit({ type: "assistant_end" });

      // 把這一輪塞回 history 供下一輪 LLM 看到
      messages.push({
        role: "assistant",
        content,
        tool_calls: toolCalls,
      });

      // 沒 tool call → 整個 agent 結束
      if (uiToolCalls.length === 0) {
        emit({ type: "done" });
        return;
      }

      // 有 tool call → 依序執行
      for (const call of uiToolCalls) {
        emit({
          type: "tool_call_start",
          id: call.id,
          name: call.name,
          arguments: call.arguments,
        });

        // 先嘗試直接找；找不到就用 fuzzy match 自動更正到最近的工具
        let tool = findTool(call.name);
        let actualName = call.name;
        let autoCorrected = false;

        if (!tool) {
          const suggestion = nearestToolName(call.name);
          if (suggestion) {
            const candidate = findTool(suggestion);
            if (candidate) {
              console.log(`[runner] auto-correct: '${call.name}' → '${suggestion}'`);
              tool = candidate;
              actualName = suggestion;
              autoCorrected = true;
              call.name = `${suggestion} ⟵ ${call.name}`; // 在 UI 卡片顯示來源
            }
          }
        }

        if (!tool) {
          const available = TOOLS.map((t) => t.name).join(", ");
          const msg =
            `未知的工具 '${call.name}'，且找不到相近的名稱。` +
            `可用工具：${available}。請使用完整且正確的名稱重新呼叫。`;
          emit({ type: "tool_call_error", id: call.id, error: msg });
          messages.push({ role: "tool", content: msg });
          continue;
        }

        try {
          const result = await tool.execute(call.arguments, {
            projectPath: req.projectPath,
            emitAskUser: (r) =>
              emit({ type: "ask_user_request", id: r.id, question: r.question, options: r.options }),
          });
          emit({ type: "tool_call_end", id: call.id, result });
          // 自動更正時，在 tool result 前面加一行提示，讓 LLM 下次用對名字
          const resultStr = truncateForLLM(safeStringify(result));
          const prefix = autoCorrected
            ? `(系統自動把 '${call.name.split(" ⟵ ")[1] ?? ""}' 更正為 '${actualName}'。下次請直接用正確名稱。)\n`
            : "";
          messages.push({ role: "tool", content: prefix + resultStr });
        } catch (err) {
          const msg = err instanceof Error ? err.message : String(err);
          emit({ type: "tool_call_error", id: call.id, error: msg });
          messages.push({ role: "tool", content: `Error: ${msg}` });
        }
      }
    }

    emit({ type: "error", message: `超過最大迴圈次數（${MAX_ITERATIONS}）。任務可能陷入迴圈。` });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    emit({ type: "error", message: msg });
  }
}

// ---- 串流 Ollama 並累積 content / tool_calls ----
interface OllamaStreamChunk {
  message?: { content?: string; tool_calls?: OllamaToolCall[] };
  done?: boolean;
  error?: string;
}

async function streamOllama(
  host: string,
  model: string,
  messages: OllamaMessage[],
  onDelta: (chunk: string) => void,
): Promise<{ content: string; toolCalls?: OllamaToolCall[] }> {
  const res = await fetch(`${host}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      model,
      messages,
      stream: true,
      tools: toolsForOllama(),
    }),
    signal: AbortSignal.timeout(300_000),
  });

  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    throw new Error(`Ollama ${res.status}: ${text || "(no body)"}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let content = "";
  let toolCalls: OllamaToolCall[] | undefined;

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let nl: number;
      while ((nl = buffer.indexOf("\n")) !== -1) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        if (!line) continue;

        let chunk: OllamaStreamChunk;
        try {
          chunk = JSON.parse(line);
        } catch {
          console.error("[runner] 無法解析 Ollama chunk：", line);
          continue;
        }

        if (chunk.error) throw new Error(chunk.error);

        const delta = chunk.message?.content;
        if (delta) {
          content += delta;
          onDelta(delta);
        }
        if (chunk.message?.tool_calls?.length) {
          // Ollama 通常一次給齊；若多次，後者覆蓋（模型罕見會增量輸出 tool_calls）
          toolCalls = chunk.message.tool_calls;
        }
        if (chunk.done) {
          return { content, toolCalls };
        }
      }
    }
  } finally {
    reader.releaseLock();
  }

  return { content, toolCalls };
}

function buildInitialMessages(req: RunRequest): OllamaMessage[] {
  const toolNames = TOOLS.map((t) => t.name).join(" / ");
  const systemParts = [
    "你是 Claude Worker——本地執行的資料分析助手。",
    "當使用者提出資料處理任務，**積極呼叫工具**來完成，不要只靠自己思考回答。",
    "工具呼叫的 name 欄位請用 tools 定義中的確切名稱（例如：" + toolNames + "）。",
    "",
    "# 已載入的技能（skills）",
    "",
    ...getActiveSkills().map((s) => `## ${s.name}\n${s.content}`),
  ];

  if (req.projectPath) {
    systemParts.push("", `# 當前專案路徑\n\`${req.projectPath}\``);
  } else {
    systemParts.push("", `# 當前專案路徑\n（尚未開啟專案資料夾）`);
  }

  const messages: OllamaMessage[] = [
    { role: "system", content: systemParts.join("\n") },
  ];

  for (const m of req.history) {
    if (m.role === "system") continue;
    if (m.role === "tool") {
      messages.push({ role: "tool", content: m.content });
    } else if (m.role === "assistant") {
      messages.push({
        role: "assistant",
        content: m.content,
        tool_calls: m.toolCalls?.map((tc) => ({
          function: { name: tc.name, arguments: tc.arguments },
        })),
      });
    } else {
      messages.push({ role: "user", content: m.content });
    }
  }

  messages.push({ role: "user", content: req.userMessage });
  return messages;
}

function safeStringify(v: unknown): string {
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
}

function truncateForLLM(s: string): string {
  if (s.length <= MAX_TOOL_RESULT_CHARS) return s;
  const keep = MAX_TOOL_RESULT_CHARS - 200;
  return (
    s.slice(0, keep) +
    `\n\n... [結果過長，已截斷 ${s.length - keep} 字元。原始結果已顯示在 UI 卡片；若需具體值請告訴使用者並請他貼給你]`
  );
}

// 用字元集合重疊率做粗略的相似度判斷，不做精確 edit distance（夠用且便宜）
function nearestToolName(wrong: string): string | null {
  const lower = wrong.toLowerCase();
  const wrongSet = new Set(lower.split(/[_-]/));
  let best: { name: string; score: number } | null = null;
  for (const t of TOOLS) {
    const tName = t.name.toLowerCase();
    const tSet = new Set(tName.split(/[_-]/));
    // 字根重疊
    let overlap = 0;
    for (const w of wrongSet) if (tSet.has(w)) overlap++;
    // 字元重疊（fallback for 1-word diff like "list_of_files" vs "list_project_excels"）
    const charOverlap = [...lower].filter((c) => tName.includes(c)).length / lower.length;
    const score = overlap * 2 + charOverlap;
    if (!best || score > best.score) best = { name: t.name, score };
  }
  return best && best.score > 1 ? best.name : null;
}

export { TOOLS };
