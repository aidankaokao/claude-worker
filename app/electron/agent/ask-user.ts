/**
 * ask_user pending-resolver 註冊
 *
 * 流程：
 *   tool.execute 呼叫 waitForHumanInput(id) → 回傳 Promise
 *   UI 收到答案 → IPC `agent:human-input` → main 呼叫 resolveHumanInput(id, answer)
 *   → Promise resolve → agent 繼續
 *
 * 10 分鐘沒人答 → 自動 reject。
 */

type Resolver = (answer: string) => void;
type Rejecter = (err: Error) => void;

const pending = new Map<string, { resolve: Resolver; reject: Rejecter; timer: NodeJS.Timeout }>();

const TIMEOUT_MS = 10 * 60 * 1000;

export function waitForHumanInput(id: string): Promise<string> {
  return new Promise<string>((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error("使用者未在 10 分鐘內回應"));
    }, TIMEOUT_MS);
    pending.set(id, { resolve, reject, timer });
  });
}

export function resolveHumanInput(id: string, answer: string): boolean {
  const p = pending.get(id);
  if (!p) return false;
  clearTimeout(p.timer);
  pending.delete(id);
  p.resolve(answer);
  return true;
}

export function cancelHumanInput(id: string, reason = "使用者取消"): boolean {
  const p = pending.get(id);
  if (!p) return false;
  clearTimeout(p.timer);
  pending.delete(id);
  p.reject(new Error(reason));
  return true;
}

export function clearAllPending(reason = "agent 被中斷") {
  for (const [id, p] of pending) {
    clearTimeout(p.timer);
    p.reject(new Error(reason));
    pending.delete(id);
  }
}
