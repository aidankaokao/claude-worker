import { useEffect, useState } from "react";
import {
  Dialog,
  DialogHeader,
  DialogTitle,
  DialogBody,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { HelpCircle } from "lucide-react";
import { Markdown } from "@/components/Markdown";

export interface AskUserRequest {
  id: string;
  question: string;
  options?: string[];
}

interface Props {
  request: AskUserRequest | null;
  onAnswer: (id: string, answer: string) => void;
  onCancel: (id: string) => void;
}

export function AskUserDialog({ request, onAnswer, onCancel }: Props) {
  const [customInput, setCustomInput] = useState("");

  // 每次新問題打開都清空輸入
  useEffect(() => {
    setCustomInput("");
  }, [request?.id]);

  if (!request) return null;

  const handleSubmit = (answer: string) => {
    if (!answer.trim()) return;
    onAnswer(request.id, answer.trim());
  };

  return (
    <Dialog open={true} onOpenChange={(open) => !open && onCancel(request.id)}>
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2">
          <HelpCircle className="h-4 w-4 text-primary" />
          Agent 需要你的回答
        </DialogTitle>
      </DialogHeader>

      <DialogBody className="space-y-4">
        <div className="rounded-md border bg-muted/40 p-3">
          <Markdown>{request.question}</Markdown>
        </div>

        {/* 預設選項 */}
        {request.options && request.options.length > 0 && (
          <div className="space-y-2">
            <div className="text-xs uppercase tracking-wider text-muted-foreground">建議選項</div>
            <div className="flex flex-col gap-1.5">
              {request.options.map((opt, i) => (
                <Button
                  key={i}
                  variant="outline"
                  className="justify-start h-auto py-2 px-3 whitespace-normal text-left"
                  onClick={() => handleSubmit(opt)}
                >
                  {opt}
                </Button>
              ))}
            </div>
          </div>
        )}

        {/* 自訂輸入 */}
        <div className="space-y-1.5">
          <div className="text-xs uppercase tracking-wider text-muted-foreground">
            或自己回答
          </div>
          <textarea
            value={customInput}
            onChange={(e) => setCustomInput(e.target.value)}
            rows={3}
            className="w-full resize-none rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring/50 placeholder:text-muted-foreground/60"
            placeholder="打自己的答案... (Cmd/Ctrl+Enter 送出)"
            onKeyDown={(e) => {
              if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                e.preventDefault();
                handleSubmit(customInput);
              }
            }}
          />
        </div>
      </DialogBody>

      <DialogFooter>
        <Button variant="ghost" onClick={() => onCancel(request.id)}>
          取消任務
        </Button>
        <Button onClick={() => handleSubmit(customInput)} disabled={!customInput.trim()}>
          送出
        </Button>
      </DialogFooter>
    </Dialog>
  );
}
