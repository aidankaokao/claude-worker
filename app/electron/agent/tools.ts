/**
 * Tool registry（後端單一來源）
 *
 * 每個 tool：
 *   - name / description / input_schema  → 給 LLM 看（Ollama tools API 格式）
 *   - execute                            → 實際執行（多數走 Python bridge，ask_user 走 native）
 *
 * 新增 Python 工具：在 TOOLS 加一筆 + 在 `python/worker.py` 對應註冊
 * 新增原生工具：execute 裡自己寫邏輯（如 ask_user）
 */
import { callTool } from "../python-bridge";
import { waitForHumanInput } from "./ask-user";

export interface ToolDefinition {
  name: string;
  description: string;
  input_schema: {
    type: "object";
    properties: Record<
      string,
      {
        type: string;
        description?: string;
        enum?: string[];
        items?: { type: string } | Record<string, unknown>;
      }
    >;
    required: string[];
  };
  execute: (args: Record<string, unknown>, ctx: ToolContext) => Promise<unknown>;
}

export interface ToolContext {
  projectPath: string | null;
  emitAskUser: (req: { id: string; question: string; options?: string[] }) => void;
}

function outputsDir(ctx: ToolContext, sub: string = ""): string {
  if (!ctx.projectPath) throw new Error("尚未開啟專案資料夾");
  const path = require("node:path") as typeof import("node:path");
  return sub ? path.join(ctx.projectPath, "outputs", sub) : path.join(ctx.projectPath, "outputs");
}

export const TOOLS: ToolDefinition[] = [
  // ============================================================
  // 探索
  // ============================================================
  {
    name: "list_project_excels",
    description:
      "列出當前專案資料夾下所有 Excel 檔（.xlsx/.xlsm），遞迴搜尋子資料夾。需要使用者先「開啟專案資料夾」。",
    input_schema: { type: "object", properties: {}, required: [] },
    execute: async (_args, ctx) => {
      if (!ctx.projectPath) throw new Error("尚未開啟專案資料夾——請告訴使用者先用左側「開啟專案資料夾」按鈕選擇。");
      return callTool("list_project_excels", { path: ctx.projectPath });
    },
  },
  {
    name: "inspect_excel",
    description:
      "快速檢視一份 Excel：列出所有分頁名、各分頁欄位、總列數、前 10 列預覽，以及是否含合併儲存格／公式。決定合併／樞紐前的第一步。",
    input_schema: {
      type: "object",
      properties: {
        path: { type: "string", description: "Excel 檔絕對路徑（.xlsx 或 .xlsm）" },
      },
      required: ["path"],
    },
    execute: async (args) => callTool("inspect_excel", args),
  },
  {
    name: "preview_sheet",
    description:
      "深入看某個分頁：回傳欄位 dtype、總列數、前 N 列預覽（預設 20 列）。比 inspect_excel 提供更細的資料樣子，適合決定 merge/pivot 細節前使用。",
    input_schema: {
      type: "object",
      properties: {
        path: { type: "string", description: "Excel 檔絕對路徑" },
        sheet_name: { type: "string", description: "分頁名" },
        rows: { type: "integer", description: "預覽列數（預設 20，上限 100）" },
      },
      required: ["path", "sheet_name"],
    },
    execute: async (args) => callTool("preview_sheet", args),
  },

  // ============================================================
  // Key 判斷
  // ============================================================
  {
    name: "analyze_column",
    description:
      "分析單一欄位內容：dtype、unique 數、null 數、top-N 最常見值、樣本值、數值統計。並回傳 key_candidacy（strong/weak/not_key）判斷這欄是否適合當 join key。",
    input_schema: {
      type: "object",
      properties: {
        path: { type: "string", description: "Excel 絕對路徑" },
        sheet_name: { type: "string", description: "分頁名" },
        column: { type: "string", description: "欄位名" },
        top_n: { type: "integer", description: "top 最常見值個數（預設 10）" },
      },
      required: ["path", "sheet_name", "column"],
    },
    execute: async (args) => callTool("analyze_column", args),
  },
  {
    name: "find_join_overlap",
    description:
      "比對兩個檔案兩個欄位的內容重疊狀況（不看欄位名，看實際值）。回傳重疊筆數、重疊比例、配對樣本、未配對樣本，以及建議（high/medium/low_overlap）。**決定 join key 前務必用這個驗證**，避免光靠欄位名猜測。",
    input_schema: {
      type: "object",
      properties: {
        left_path: { type: "string", description: "左邊檔案絕對路徑" },
        left_sheet: { type: "string", description: "左邊分頁名" },
        left_col: { type: "string", description: "左邊要比對的欄位" },
        right_path: { type: "string", description: "右邊檔案絕對路徑" },
        right_sheet: { type: "string", description: "右邊分頁名" },
        right_col: { type: "string", description: "右邊要比對的欄位" },
      },
      required: ["left_path", "left_sheet", "left_col", "right_path", "right_sheet", "right_col"],
    },
    execute: async (args) => callTool("find_join_overlap", args),
  },

  // ============================================================
  // Merge
  // ============================================================
  {
    name: "merge_tables",
    description:
      "從一個 base 檔開始，依序 merge 多個 join 表，結果寫到 outputs/master_<timestamp>.xlsx（永遠寫新檔，不覆寫原始）。**執行前務必先用 find_join_overlap 驗證 key，並用 ask_user 確認計畫**。",
    input_schema: {
      type: "object",
      properties: {
        base: {
          type: "object",
          description: "{path, sheet} 當 fact 表起點（通常是交易紀錄）",
        },
        joins: {
          type: "array",
          description:
            '要 join 進來的設定清單。每項：{path, sheet, how, left_on, right_on}。how 為 "left"|"right"|"inner"|"outer"。',
          items: { type: "object" },
        },
      },
      required: ["base", "joins"],
    },
    execute: async (args, ctx) => {
      const dir = outputsDir(ctx);
      return callTool("merge_tables", { ...args, output_dir: dir });
    },
  },

  // ============================================================
  // Pivot / Chart
  // ============================================================
  {
    name: "run_pivot",
    description:
      "對總表做 pandas pivot_table。結果會 append 到 outputs/pivots_<timestamp>.xlsx 的一個新分頁（多次呼叫時共用同一份檔）。",
    input_schema: {
      type: "object",
      properties: {
        master_path: { type: "string", description: "總表檔絕對路徑" },
        master_sheet: { type: "string", description: "總表分頁名（通常是 '總表'）" },
        index: {
          type: "array",
          description: "列維度欄位清單（例 ['所在廠區']）",
          items: { type: "string" },
        },
        columns: {
          type: "array",
          description: "行維度欄位清單（可選，例 ['月份']）",
          items: { type: "string" },
        },
        values: { type: "string", description: "要彙總的數值欄（例 '停機時間_分鐘'）" },
        aggfunc: {
          type: "string",
          description: "彙總函式",
          enum: ["sum", "count", "mean", "median", "min", "max", "nunique"],
        },
        pivot_name: { type: "string", description: "這份樞紐的分頁名（例：'廠區月份'）" },
        output_name: { type: "string", description: "可選：指定輸出檔名（若要 append 到同一份）" },
      },
      required: ["master_path", "master_sheet", "index", "values", "aggfunc", "pivot_name"],
    },
    execute: async (args, ctx) => {
      const dir = outputsDir(ctx);
      return callTool("run_pivot", { ...args, output_dir: dir });
    },
  },
  {
    name: "render_chart",
    description:
      "從一個二維樞紐分頁產 PNG 圖表。支援 bar / stacked_bar / line / pie。輸出存在 outputs/charts/。",
    input_schema: {
      type: "object",
      properties: {
        data_path: { type: "string", description: "資料檔（通常是 run_pivot 產出的 pivots_*.xlsx）" },
        sheet_name: { type: "string", description: "分頁名" },
        chart_type: {
          type: "string",
          description: "圖表類型",
          enum: ["bar", "stacked_bar", "line", "pie"],
        },
        title: { type: "string", description: "圖表標題" },
        ylabel: { type: "string", description: "Y 軸標籤（可選）" },
        xlabel: { type: "string", description: "X 軸標籤（可選）" },
      },
      required: ["data_path", "sheet_name", "chart_type", "title"],
    },
    execute: async (args, ctx) => {
      const dir = outputsDir(ctx, "charts");
      return callTool("render_chart", { ...args, output_dir: dir });
    },
  },

  // ============================================================
  // 雙向：問使用者
  // ============================================================
  {
    name: "ask_user",
    description:
      "當你不確定某個決策（欄位映射、要用哪個 key、slide 對應、資料清理規則等）時，用這個向使用者提問，等待他們的答案再繼續。問題要具體、可回答；若有明確選項請列出。信心不足絕不猜，直接問。",
    input_schema: {
      type: "object",
      properties: {
        question: {
          type: "string",
          description:
            "問使用者的具體問題。要足夠 context 讓對方能立刻回答（不是泛問『你要什麼』）。",
        },
        options: {
          type: "array",
          description:
            "可選擇的選項清單（可選）。例：['用 設備編號 當 key', '用 設備ID 當 key', '先不合併']。留空則讓使用者自由輸入。",
          items: { type: "string" },
        },
      },
      required: ["question"],
    },
    execute: async (args, ctx) => {
      const id = (globalThis.crypto?.randomUUID?.() ?? String(Date.now() + Math.random()));
      const question = String(args.question ?? "");
      const options = Array.isArray(args.options) ? (args.options as string[]) : undefined;
      ctx.emitAskUser({ id, question, options });
      const answer = await waitForHumanInput(id);
      return { answer };
    },
  },
];

/** 給 LLM 看的 Ollama tools 格式 */
export function toolsForOllama() {
  return TOOLS.map((t) => ({
    type: "function" as const,
    function: {
      name: t.name,
      description: t.description,
      parameters: t.input_schema,
    },
  }));
}

export function findTool(name: string): ToolDefinition | undefined {
  return TOOLS.find((t) => t.name === name);
}
