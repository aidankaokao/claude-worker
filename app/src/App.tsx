import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { SettingsDialog } from "@/components/SettingsDialog";
import { ToolCallCard } from "@/components/ToolCallCard";
import { AskUserDialog, type AskUserRequest } from "@/components/AskUserDialog";
import { Markdown } from "@/components/Markdown";
import { useConfig } from "@/hooks/useConfig";
import type { AgentEvent, Message, ToolCall } from "@/types/agent";
import { FolderOpen, Plus, Settings, Send, Loader2, User, Bot } from "lucide-react";

export default function App() {
  const { config, loading, save } = useConfig();
  const [showSettings, setShowSettings] = useState(false);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [askRequest, setAskRequest] = useState<AskUserRequest | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  // 首次啟動若沒設定 model → 自動跳設定
  useEffect(() => {
    if (!loading && config && !config.ollamaModel) {
      setShowSettings(true);
    }
  }, [loading, config]);

  // 自動捲到底
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, thinking]);

  // 訂閱 main process 的 agent 事件（支援串流）
  const handleAgentEvent = useCallback((...args: unknown[]) => {
    const ev = args[0] as AgentEvent;
    setMessages((prev) => {
      switch (ev.type) {
        case "assistant_start": {
          // 新增空的 assistant bubble，等 delta 進來填內容
          return [...prev, { role: "assistant", content: "" }];
        }
        case "assistant_delta": {
          // 把 delta append 到最後一則 assistant 訊息
          const last = prev[prev.length - 1];
          if (last?.role !== "assistant") return prev;
          return [
            ...prev.slice(0, -1),
            { ...last, content: last.content + ev.content },
          ];
        }
        case "assistant_tool_calls": {
          // 在最後一則 assistant 訊息加上 toolCalls
          const last = prev[prev.length - 1];
          if (last?.role !== "assistant") return prev;
          return [
            ...prev.slice(0, -1),
            { ...last, toolCalls: ev.toolCalls },
          ];
        }
        case "assistant_end": {
          // no-op；留著以後要做淡入／動畫再用
          return prev;
        }
        case "tool_call_start": {
          return updateToolCall(prev, ev.id, { status: "running" });
        }
        case "tool_call_end": {
          return updateToolCall(prev, ev.id, { status: "done", result: ev.result });
        }
        case "tool_call_error": {
          return updateToolCall(prev, ev.id, { status: "error", error: ev.error });
        }
        default:
          return prev;
      }
    });

    if (ev.type === "ask_user_request") {
      setAskRequest({ id: ev.id, question: ev.question, options: ev.options });
    } else if (ev.type === "done") {
      setThinking(false);
    } else if (ev.type === "error") {
      setError(ev.message);
      setThinking(false);
    }
  }, []);

  const handleAskAnswer = useCallback(async (id: string, answer: string) => {
    setAskRequest(null);
    await window.ipc.invoke("agent:human-input", { id, answer });
  }, []);

  const handleAskCancel = useCallback(async (id: string) => {
    setAskRequest(null);
    await window.ipc.invoke("agent:human-input", { id, answer: null });
  }, []);

  useEffect(() => {
    const off = window.ipc.on("agent:event", handleAgentEvent);
    return () => off();
  }, [handleAgentEvent]);

  async function handleSend() {
    if (!input.trim() || !config?.ollamaModel || thinking) return;
    const userMsg: Message = { role: "user", content: input.trim() };
    const history = [...messages];
    setMessages([...history, userMsg]);
    setInput("");
    setThinking(true);
    setError(null);

    try {
      await window.ipc.invoke("agent:run", {
        userMessage: userMsg.content,
        history,
      });
      // agent 結束（done / error event 已處理 thinking 狀態）
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
      setThinking(false);
    }
  }

  async function handlePickFolder() {
    const folder = await window.ipc.invoke<string | null>("workspace:pick-folder");
    if (folder) await save({ projectPath: folder });
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      handleSend();
    }
  }

  const projectName = config?.projectPath?.split("/").filter(Boolean).pop() ?? null;

  return (
    <div className="flex h-full bg-background text-foreground">
      {/* Sidebar */}
      <aside className="w-72 shrink-0 border-r bg-sidebar text-sidebar-foreground flex flex-col">
        <div
          className="h-12 flex items-center px-4 border-b select-none"
          style={{ WebkitAppRegion: "drag" } as React.CSSProperties}
        >
          <span className="font-semibold text-sm pl-16">Claude Worker</span>
        </div>

        <div className="p-3 space-y-2">
          <Button
            variant="secondary"
            size="sm"
            className="w-full justify-start"
            onClick={() => {
              setMessages([]);
              setError(null);
            }}
          >
            <Plus />
            新任務
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="w-full justify-start"
            onClick={handlePickFolder}
          >
            <FolderOpen />
            {projectName ? `專案：${projectName}` : "開啟專案資料夾"}
          </Button>
        </div>

        <div className="flex-1 overflow-y-auto px-3">
          <div className="text-xs text-muted-foreground/70 px-2 py-4 space-y-3">
            {config?.projectPath ? (
              <div className="space-y-1">
                <div className="uppercase tracking-wider text-[10px]">專案路徑</div>
                <div className="font-mono text-[11px] break-all text-muted-foreground">
                  {config.projectPath}
                </div>
              </div>
            ) : (
              "尚未開啟專案"
            )}

            <div className="space-y-1 pt-3 border-t">
              <div className="uppercase tracking-wider text-[10px]">已載入 Skill</div>
              <div className="text-[11px] text-muted-foreground space-y-0.5">
                <div>• data-analysis</div>
                <div>• build-master-table</div>
              </div>
            </div>

            <div className="space-y-1 pt-3 border-t">
              <div className="uppercase tracking-wider text-[10px]">可用 Tools</div>
              <div className="text-[11px] text-muted-foreground font-mono space-y-0.5">
                <div>• list_project_excels</div>
                <div>• inspect_excel / preview_sheet</div>
                <div>• analyze_column</div>
                <div>• find_join_overlap</div>
                <div>• merge_tables</div>
                <div>• run_pivot / render_chart</div>
                <div>• ask_user</div>
              </div>
            </div>
          </div>
        </div>

        <div className="border-t p-3">
          <Button
            variant="ghost"
            size="sm"
            className="w-full justify-start"
            onClick={() => setShowSettings(true)}
          >
            <Settings />
            設定
          </Button>
          <div className="mt-2 px-2 text-[10px] text-muted-foreground/70 font-mono truncate">
            {config?.ollamaModel ? `✓ ${config.ollamaModel}` : "✗ 未設定 model"}
          </div>
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 flex flex-col min-w-0">
        <div
          className="h-12 flex items-center justify-between px-4 border-b select-none"
          style={{ WebkitAppRegion: "drag" } as React.CSSProperties}
        >
          <span className="text-sm text-muted-foreground">
            {messages.length === 0 ? "新對話" : `${messages.length} 則訊息`}
          </span>
          <span className="text-xs text-muted-foreground/60 font-mono">
            {config?.ollamaModel ?? "未設定"}
          </span>
        </div>

        <div ref={scrollRef} className="flex-1 overflow-y-auto">
          {messages.length === 0 && !thinking ? (
            <EmptyState onSettings={() => setShowSettings(true)} hasModel={!!config?.ollamaModel} />
          ) : (
            <div className="max-w-3xl mx-auto px-6 py-8 space-y-6">
              {messages.map((m, i) => {
                const isLast = i === messages.length - 1;
                const streaming = thinking && isLast && m.role === "assistant";
                return <MessageBubble key={i} message={m} streaming={streaming} />;
              })}
              {/* 只在「還沒開始串流」的空窗期顯示思考中 */}
              {thinking && messages[messages.length - 1]?.role === "user" && (
                <div className="flex items-start gap-3">
                  <div className="h-8 w-8 rounded-full bg-secondary flex items-center justify-center shrink-0">
                    <Bot className="h-4 w-4" />
                  </div>
                  <div className="flex items-center gap-2 py-2 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    思考中...
                  </div>
                </div>
              )}
              {error && (
                <div className="rounded-md border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                  <strong>錯誤：</strong> {error}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="border-t p-4">
          <div className="max-w-3xl mx-auto">
            <div className="relative">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                rows={3}
                className="w-full resize-none rounded-lg border bg-background px-3 py-2.5 pr-12 text-sm focus:outline-none focus:ring-2 focus:ring-ring/50 placeholder:text-muted-foreground/60"
                placeholder={
                  config?.ollamaModel
                    ? "描述你想做的事…  (Enter 送出，Shift+Enter 換行)"
                    : "請先到設定選擇 model"
                }
                disabled={!config?.ollamaModel || thinking}
              />
              <Button
                size="icon"
                className="absolute right-2 bottom-2 h-8 w-8"
                disabled={!input.trim() || !config?.ollamaModel || thinking}
                onClick={handleSend}
              >
                {thinking ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Send className="h-4 w-4" />
                )}
              </Button>
            </div>
            <p className="text-[10px] text-muted-foreground/60 mt-2 text-center">
              本地執行 · 資料不離開你的電腦
            </p>
          </div>
        </div>
      </main>

      {config && (
        <SettingsDialog
          open={showSettings}
          onOpenChange={setShowSettings}
          config={config}
          onSave={save}
        />
      )}

      <AskUserDialog
        request={askRequest}
        onAnswer={handleAskAnswer}
        onCancel={handleAskCancel}
      />
    </div>
  );
}

function updateToolCall(messages: Message[], id: string, patch: Partial<ToolCall>): Message[] {
  return messages.map((m) => {
    if (m.role !== "assistant" || !m.toolCalls) return m;
    const idx = m.toolCalls.findIndex((tc) => tc.id === id);
    if (idx === -1) return m;
    const nextCalls = [...m.toolCalls];
    nextCalls[idx] = { ...nextCalls[idx], ...patch };
    return { ...m, toolCalls: nextCalls };
  });
}

function EmptyState({ onSettings, hasModel }: { onSettings: () => void; hasModel: boolean }) {
  return (
    <div className="max-w-3xl mx-auto px-6 py-16 text-center">
      <div className="inline-flex items-center justify-center h-16 w-16 rounded-2xl bg-secondary mb-6">
        <Send className="h-6 w-6 text-muted-foreground" />
      </div>
      <h2 className="text-xl font-semibold mb-2">
        {hasModel ? "準備好開始了嗎？" : "先完成設定"}
      </h2>
      {hasModel ? (
        <>
          <p className="text-sm text-muted-foreground mb-2">
            先用左側「開啟專案資料夾」選個放 Excel 的資料夾，然後試試：
          </p>
          <ul className="text-xs text-muted-foreground/80 space-y-1 inline-block text-left">
            <li>• 「這個專案裡有什麼檔案？」</li>
            <li>• 「看一下 01_生產異常紀錄.xlsx 內容」</li>
            <li>• 「我有哪些 Excel 可以用？」</li>
          </ul>
        </>
      ) : (
        <>
          <p className="text-sm text-muted-foreground mb-4">
            先設定 Ollama endpoint 與選擇要用的 model。
          </p>
          <Button size="sm" onClick={onSettings}>
            <Settings />
            開啟設定
          </Button>
        </>
      )}
    </div>
  );
}

function MessageBubble({ message, streaming }: { message: Message; streaming?: boolean }) {
  if (message.role === "user") {
    return (
      <div className="flex items-start gap-3">
        <div className="h-8 w-8 rounded-full bg-primary text-primary-foreground flex items-center justify-center shrink-0">
          <User className="h-4 w-4" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="text-xs text-muted-foreground mb-1 font-medium">你</div>
          <div className="text-sm whitespace-pre-wrap leading-relaxed">{message.content}</div>
        </div>
      </div>
    );
  }
  if (message.role === "assistant") {
    return (
      <div className="flex items-start gap-3">
        <div className="h-8 w-8 rounded-full bg-secondary flex items-center justify-center shrink-0">
          <Bot className="h-4 w-4" />
        </div>
        <div className="flex-1 min-w-0 space-y-2">
          <div className="text-xs text-muted-foreground mb-1 font-medium">Assistant</div>
          {(message.content || streaming) && (
            <div>
              {message.content && <Markdown>{message.content}</Markdown>}
              {streaming && <span className="streaming-cursor" />}
            </div>
          )}
          {message.toolCalls && message.toolCalls.length > 0 && (
            <div className="space-y-2">
              {message.toolCalls.map((tc) => (
                <ToolCallCard key={tc.id} call={tc} />
              ))}
            </div>
          )}
        </div>
      </div>
    );
  }
  return null;
}
