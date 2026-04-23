import { app, BrowserWindow, ipcMain, dialog } from "electron";
import path from "node:path";
import fs from "node:fs/promises";
import os from "node:os";
import { callTool, shutdownWorker } from "./python-bridge";
import { runAgent, type UIMessage } from "./agent/runner";
import { resolveHumanInput, cancelHumanInput } from "./agent/ask-user";

const isDev = process.env.NODE_ENV === "development";

let mainWindow: BrowserWindow | null = null;

// ==================== 設定檔 ====================
const configDir = path.join(os.homedir(), ".claude-worker");
const configFile = path.join(configDir, "config.json");

interface AppConfig {
  ollamaHost: string;
  ollamaModel: string;
  projectPath: string | null;
}

const defaultConfig: AppConfig = {
  ollamaHost: "http://localhost:11434",
  ollamaModel: "",
  projectPath: null,
};

async function readConfig(): Promise<AppConfig> {
  try {
    const raw = await fs.readFile(configFile, "utf-8");
    return { ...defaultConfig, ...JSON.parse(raw) };
  } catch {
    return { ...defaultConfig };
  }
}

async function writeConfig(cfg: AppConfig): Promise<AppConfig> {
  await fs.mkdir(configDir, { recursive: true });
  await fs.writeFile(configFile, JSON.stringify(cfg, null, 2), "utf-8");
  return cfg;
}

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    titleBarStyle: "hiddenInset",
    backgroundColor: "#0a0a0a",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  if (isDev) {
    await mainWindow.loadURL("http://localhost:9173");
  } else {
    await mainWindow.loadFile(path.join(__dirname, "../dist/index.html"));
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

// ==================== IPC handlers ====================
ipcMain.handle("app:get-version", () => app.getVersion());
ipcMain.handle("app:get-platform", () => process.platform);

// --- 設定 ---
ipcMain.handle("config:get", () => readConfig());
ipcMain.handle("config:set", async (_e, cfg: AppConfig) => writeConfig(cfg));

// --- 專案資料夾 picker ---
ipcMain.handle("workspace:pick-folder", async () => {
  const win = BrowserWindow.getFocusedWindow();
  const res = await dialog.showOpenDialog(win!, {
    properties: ["openDirectory"],
    title: "選擇專案資料夾",
  });
  if (res.canceled || !res.filePaths.length) return null;
  return res.filePaths[0];
});

// --- Excel 檔 picker（測試工具用） ---
ipcMain.handle("workspace:pick-excel-file", async () => {
  const win = BrowserWindow.getFocusedWindow();
  const res = await dialog.showOpenDialog(win!, {
    properties: ["openFile"],
    title: "選擇 Excel 檔案",
    filters: [{ name: "Excel", extensions: ["xlsx", "xlsm"] }],
  });
  if (res.canceled || !res.filePaths.length) return null;
  return res.filePaths[0];
});

// --- Ollama: 列出已下載的 model ---
ipcMain.handle("ollama:list-models", async (_e, host?: string) => {
  const base = host || (await readConfig()).ollamaHost;
  try {
    const res = await fetch(`${base}/api/tags`, { signal: AbortSignal.timeout(5000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = (await res.json()) as { models?: { name: string; size: number }[] };
    return data.models || [];
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    throw new Error(`無法連線 Ollama：${msg}`);
  }
});

// --- Python 工具呼叫（通用 dispatcher） ---
ipcMain.handle(
  "tools:call",
  async (_e, args: { tool: string; params?: Record<string, unknown> }) => {
    return callTool(args.tool, args.params ?? {});
  },
);

// --- 使用者回答 ask_user 的答案 ---
ipcMain.handle(
  "agent:human-input",
  async (_e, args: { id: string; answer: string | null }) => {
    if (args.answer === null) {
      return cancelHumanInput(args.id);
    }
    return resolveHumanInput(args.id, args.answer);
  },
);

// --- Agent 執行（events 透過 webContents 推播） ---
ipcMain.handle(
  "agent:run",
  async (
    e,
    args: { userMessage: string; history: UIMessage[] },
  ) => {
    const win = BrowserWindow.fromWebContents(e.sender);
    if (!win) throw new Error("找不到視窗");
    const cfg = await readConfig();
    if (!cfg.ollamaModel) throw new Error("尚未設定 model，請先到設定配置");
    await runAgent(win, {
      model: cfg.ollamaModel,
      host: cfg.ollamaHost,
      userMessage: args.userMessage,
      history: args.history,
      projectPath: cfg.projectPath,
    });
    return { ok: true };
  },
);

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  shutdownWorker();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  shutdownWorker();
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
