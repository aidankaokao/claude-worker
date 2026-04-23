import { useEffect, useState } from "react";
import {
  Dialog,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogBody,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Loader2, CheckCircle2, XCircle } from "lucide-react";
import type { AppConfig } from "@/hooks/useConfig";

interface OllamaModel {
  name: string;
  size: number;
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  config: AppConfig;
  onSave: (patch: Partial<AppConfig>) => Promise<AppConfig | undefined>;
}

type TestState =
  | { kind: "idle" }
  | { kind: "testing" }
  | { kind: "ok"; models: OllamaModel[] }
  | { kind: "error"; message: string };

export function SettingsDialog({ open, onOpenChange, config, onSave }: Props) {
  const [host, setHost] = useState(config.ollamaHost);
  const [model, setModel] = useState(config.ollamaModel);
  const [test, setTest] = useState<TestState>({ kind: "idle" });
  const [saving, setSaving] = useState(false);

  // 對話框一打開時，同步目前設定
  useEffect(() => {
    if (open) {
      setHost(config.ollamaHost);
      setModel(config.ollamaModel);
      setTest({ kind: "idle" });
    }
  }, [open, config]);

  // 對話框打開時自動測一次連線
  useEffect(() => {
    if (open) testConnection(config.ollamaHost);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function testConnection(h: string) {
    setTest({ kind: "testing" });
    try {
      const models = await window.ipc.invoke<OllamaModel[]>("ollama:list-models", h);
      setTest({ kind: "ok", models });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setTest({ kind: "error", message: msg });
    }
  }

  async function handleSave() {
    setSaving(true);
    try {
      await onSave({ ollamaHost: host, ollamaModel: model });
      onOpenChange(false);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogHeader>
        <DialogTitle>設定</DialogTitle>
        <DialogDescription>設定 Ollama 連線。所有資料儲存在本機。</DialogDescription>
      </DialogHeader>

      <DialogBody className="space-y-5">
        {/* Host */}
        <div className="space-y-1.5">
          <label className="text-sm font-medium">Ollama Host</label>
          <div className="flex gap-2">
            <Input
              value={host}
              onChange={(e) => setHost(e.target.value)}
              placeholder="http://localhost:11434"
              className="font-mono text-xs"
            />
            <Button
              variant="outline"
              size="sm"
              onClick={() => testConnection(host)}
              disabled={test.kind === "testing"}
            >
              測試
            </Button>
          </div>
          <div className="text-xs min-h-[1.25rem] flex items-center gap-1.5">
            {test.kind === "idle" && (
              <span className="text-muted-foreground/60">尚未測試</span>
            )}
            {test.kind === "testing" && (
              <>
                <Loader2 className="h-3 w-3 animate-spin" />
                <span className="text-muted-foreground">連線中...</span>
              </>
            )}
            {test.kind === "ok" && (
              <>
                <CheckCircle2 className="h-3 w-3 text-green-500" />
                <span className="text-green-500">
                  連線成功（找到 {test.models.length} 個 model）
                </span>
              </>
            )}
            {test.kind === "error" && (
              <>
                <XCircle className="h-3 w-3 text-red-500" />
                <span className="text-red-500">{test.message}</span>
              </>
            )}
          </div>
        </div>

        {/* Model */}
        <div className="space-y-1.5">
          <label className="text-sm font-medium">使用的 Model</label>
          {test.kind === "ok" && test.models.length > 0 ? (
            <select
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-sm focus:outline-none focus:ring-1 focus:ring-ring"
            >
              <option value="">（請選擇）</option>
              {test.models.map((m) => (
                <option key={m.name} value={m.name}>
                  {m.name} ({(m.size / 1_000_000_000).toFixed(1)} GB)
                </option>
              ))}
            </select>
          ) : (
            <Input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="例：gemma3:27b, gpt-oss:20b"
              className="font-mono text-xs"
            />
          )}
          <p className="text-xs text-muted-foreground/70">
            連線成功後會自動列出可選清單；若仍未成功可先手動輸入 model name。
          </p>
        </div>
      </DialogBody>

      <DialogFooter>
        <Button variant="ghost" onClick={() => onOpenChange(false)}>
          取消
        </Button>
        <Button onClick={handleSave} disabled={saving || !host || !model}>
          {saving && <Loader2 className="h-4 w-4 animate-spin" />}
          儲存
        </Button>
      </DialogFooter>
    </Dialog>
  );
}
