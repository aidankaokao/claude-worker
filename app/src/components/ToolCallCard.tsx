import { useState } from "react";
import { cn } from "@/lib/utils";
import { CheckCircle2, XCircle, Loader2, ChevronRight, Wrench } from "lucide-react";
import type { ToolCall } from "@/types/agent";

interface Props {
  call: ToolCall;
}

export function ToolCallCard({ call }: Props) {
  const [open, setOpen] = useState(false);

  const statusIcon = {
    pending: <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />,
    running: <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />,
    done: <CheckCircle2 className="h-3.5 w-3.5 text-green-600" />,
    error: <XCircle className="h-3.5 w-3.5 text-destructive" />,
  }[call.status];

  const statusText = {
    pending: "等待執行",
    running: "執行中",
    done: "完成",
    error: "錯誤",
  }[call.status];

  return (
    <div
      className={cn(
        "rounded-md border bg-card text-card-foreground overflow-hidden",
        call.status === "error" && "border-destructive/40 bg-destructive/5",
        call.status === "done" && "border-border",
      )}
    >
      <button
        className="w-full flex items-center gap-2 px-3 py-2 hover:bg-accent/50 transition text-left"
        onClick={() => setOpen((v) => !v)}
      >
        <ChevronRight
          className={cn("h-3.5 w-3.5 text-muted-foreground transition-transform", open && "rotate-90")}
        />
        <Wrench className="h-3.5 w-3.5 text-muted-foreground" />
        <code className="text-xs font-mono font-medium">{call.name}</code>
        <div className="flex items-center gap-1 ml-auto text-xs text-muted-foreground">
          {statusIcon}
          <span>{statusText}</span>
        </div>
      </button>

      {open && (
        <div className="border-t bg-muted/30 px-3 py-2 space-y-2">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1">
              輸入參數
            </div>
            <pre className="text-[11px] font-mono bg-background/60 rounded p-2 overflow-x-auto whitespace-pre-wrap break-all">
              {JSON.stringify(call.arguments, null, 2)}
            </pre>
          </div>
          {call.status === "done" && call.result !== undefined && (
            <div>
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1">
                結果
              </div>
              <pre className="text-[11px] font-mono bg-background/60 rounded p-2 overflow-x-auto max-h-80 whitespace-pre-wrap break-all">
                {typeof call.result === "string"
                  ? call.result
                  : JSON.stringify(call.result, null, 2)}
              </pre>
            </div>
          )}
          {call.status === "error" && call.error && (
            <div>
              <div className="text-[10px] uppercase tracking-wider text-destructive/80 mb-1">
                錯誤
              </div>
              <pre className="text-[11px] font-mono bg-destructive/10 text-destructive rounded p-2 overflow-x-auto whitespace-pre-wrap break-all">
                {call.error}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
