/**
 * Python bridge：長駐一個 Python worker subprocess，用 JSON-RPC over stdio 呼叫工具。
 *
 * - 第一次呼叫時自動啟動 worker
 * - worker 掛掉會自動重啟
 * - 每次呼叫自動帶遞增 id；pending map 紀錄 resolver
 * - 60 秒 timeout
 */
import { spawn, type ChildProcess } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

interface PendingCall {
  resolve: (v: unknown) => void;
  reject: (e: Error) => void;
  timer: NodeJS.Timeout;
}

let worker: ChildProcess | null = null;
let stdoutBuffer = "";
const pending = new Map<string, PendingCall>();
let nextId = 1;

const CALL_TIMEOUT_MS = 60_000;

function getAppRoot(): string {
  // __dirname = dist-electron/ when bundled. App root 是上一層。
  return path.resolve(__dirname, "..");
}

function getPythonExec(): string {
  const root = getAppRoot();
  const exec =
    process.platform === "win32"
      ? path.join(root, "python", ".venv", "Scripts", "python.exe")
      : path.join(root, "python", ".venv", "bin", "python");
  return exec;
}

function getWorkerScript(): string {
  return path.join(getAppRoot(), "python", "worker.py");
}

function ensureWorker(): ChildProcess {
  if (worker && !worker.killed && worker.exitCode === null) return worker;

  const py = getPythonExec();
  const script = getWorkerScript();

  if (!existsSync(py)) {
    throw new Error(
      `找不到 Python 執行檔：${py}\n請先執行 ./start.sh（會自動建立 venv）或手動建立 python/.venv/`,
    );
  }
  if (!existsSync(script)) {
    throw new Error(`找不到 worker script：${script}`);
  }

  console.log("[python-bridge] spawning worker:", py, script);
  worker = spawn(py, ["-u", script], {
    stdio: ["pipe", "pipe", "pipe"],
    cwd: path.join(getAppRoot(), "python"),
    env: {
      ...process.env,
      PYTHONUNBUFFERED: "1",
      PYTHONIOENCODING: "utf-8",
    },
  });

  worker.stdout!.setEncoding("utf-8");
  worker.stderr!.setEncoding("utf-8");

  worker.stdout!.on("data", (chunk: string) => {
    stdoutBuffer += chunk;
    let idx: number;
    while ((idx = stdoutBuffer.indexOf("\n")) !== -1) {
      const line = stdoutBuffer.slice(0, idx).trim();
      stdoutBuffer = stdoutBuffer.slice(idx + 1);
      if (!line) continue;
      handleResponse(line);
    }
  });

  worker.stderr!.on("data", (chunk: string) => {
    console.error("[python]", chunk.trimEnd());
  });

  worker.on("exit", (code, signal) => {
    console.log(`[python-bridge] worker exited code=${code} signal=${signal}`);
    worker = null;
    stdoutBuffer = "";
    // 未完成的呼叫一律 reject
    for (const [id, p] of pending.entries()) {
      clearTimeout(p.timer);
      p.reject(new Error("Python worker 已結束"));
      pending.delete(id);
    }
  });

  worker.on("error", (err) => {
    console.error("[python-bridge] worker error:", err);
  });

  return worker;
}

function handleResponse(line: string) {
  let msg: { id: string | null; result?: unknown; error?: string; traceback?: string };
  try {
    msg = JSON.parse(line);
  } catch (e) {
    console.error("[python-bridge] 無法解析回應：", line);
    return;
  }
  const id = msg.id ? String(msg.id) : null;
  if (!id) {
    console.error("[python-bridge] 回應沒有 id：", msg);
    return;
  }
  const call = pending.get(id);
  if (!call) {
    console.warn("[python-bridge] 收到未知 id 的回應：", id);
    return;
  }
  pending.delete(id);
  clearTimeout(call.timer);
  if (msg.error) {
    const err = new Error(msg.error);
    if (msg.traceback) (err as Error & { traceback?: string }).traceback = msg.traceback;
    call.reject(err);
  } else {
    call.resolve(msg.result);
  }
}

export async function callTool<T = unknown>(
  tool: string,
  params: Record<string, unknown> = {},
): Promise<T> {
  const w = ensureWorker();
  const id = String(nextId++);
  const request = JSON.stringify({ id, method: tool, params });

  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => {
      if (pending.has(id)) {
        pending.delete(id);
        reject(new Error(`Python tool '${tool}' 超時（${CALL_TIMEOUT_MS / 1000} 秒）`));
      }
    }, CALL_TIMEOUT_MS);

    pending.set(id, { resolve: resolve as (v: unknown) => void, reject, timer });
    w.stdin!.write(request + "\n", (err) => {
      if (err) {
        const p = pending.get(id);
        if (p) {
          clearTimeout(p.timer);
          pending.delete(id);
          reject(err);
        }
      }
    });
  });
}

export function shutdownWorker() {
  if (worker) {
    worker.kill();
    worker = null;
  }
}
