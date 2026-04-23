/**
 * Agent 相關型別，前後端共用
 */

export interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  status: "pending" | "running" | "done" | "error";
  result?: unknown;
  error?: string;
}

export type Message =
  | { role: "user"; content: string }
  | { role: "assistant"; content: string; toolCalls?: ToolCall[] }
  | { role: "tool"; toolCallId: string; toolName: string; content: string }
  | { role: "system"; content: string };

/**
 * 一輪 assistant 生成的生命週期：
 *   assistant_start
 *     assistant_delta*       (邊串流邊 emit)
 *   [assistant_tool_calls]   (LLM 決定要呼叫 tool 時)
 *   assistant_end
 *   [tool_call_start → tool_call_end|error] * N
 *   (若有 tool，再回到 assistant_start；沒有就 done)
 */
export type AgentEvent =
  | { type: "assistant_start" }
  | { type: "assistant_delta"; content: string }
  | { type: "assistant_tool_calls"; toolCalls: ToolCall[] }
  | { type: "assistant_end" }
  | { type: "tool_call_start"; id: string; name: string; arguments: Record<string, unknown> }
  | { type: "tool_call_end"; id: string; result: unknown }
  | { type: "tool_call_error"; id: string; error: string }
  | { type: "ask_user_request"; id: string; question: string; options?: string[] }
  | { type: "done" }
  | { type: "error"; message: string };
