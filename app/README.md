# Claude Worker — Desktop Agent

本地優先的資料分析 agent 桌面 app。把多份 Excel 合成總表、做樞紐、產圖表。底層 LLM 用 Ollama 跑；Python 端（pandas / openpyxl / matplotlib）負責實際資料處理。

這份 reference project 適合拿來當：
- **本地 agent 架構模板**（Ollama tool calling + skill 系統）
- **Python ↔ Electron 橋接範例**（JSON-RPC over stdio 長駐 worker）
- **Claude Skills SKILL.md 格式實作參考**
- **前端串接 agent 事件的範例**（streaming、tool call 卡片、ask_user dialog）

---

## Stack

- **Electron 33** — 桌面殼
- **React 19** + **Vite 6** + **TypeScript 5.7**
- **Tailwind 4** + **shadcn/ui**（new-york）+ **lucide-react**
- **Ollama** — 本地 LLM（gemma3:e4b / gpt-oss:20b / llama3.1:8b 等）
- **Python 3.11+** + pandas / openpyxl / matplotlib（auto-venv）
- **react-markdown + remark-gfm** — 渲染 LLM 回覆

---

## 目錄結構

```
app/
├── start.sh                  # 一鍵啟動（首次自動裝依賴、建 venv、清 port）
├── package.json
├── tsconfig.{json,web,node}.json
├── vite.config.ts
├── index.html
├── components.json           # shadcn 設定
├── scripts/
│   └── build-electron.mjs    # esbuild 打包 main + preload
├── electron/
│   ├── main.ts               # Electron 主行程 + 所有 IPC handler
│   ├── preload.ts            # window.ipc bridge
│   ├── python-bridge.ts      # 長駐 Python worker 的 JSON-RPC stdio
│   ├── global.d.ts           # *.md import 型別宣告
│   └── agent/
│       ├── runner.ts         # Agent loop（streaming + tool calling + fuzzy auto-correct）
│       ├── tools.ts          # Tool registry（9 個 tool）
│       ├── skills.ts         # Skill registry（Claude Skills 格式）
│       ├── ask-user.ts       # ask_user 的 pending resolver
│       └── skills/
│           ├── data-analysis/SKILL.md
│           └── build-master-table/SKILL.md
├── python/
│   ├── requirements.txt
│   ├── worker.py             # JSON-RPC stdio worker（註冊所有 tool）
│   ├── .venv/                # 首次 start.sh 自動建
│   └── tools/
│       ├── __init__.py
│       ├── excel_inspector.py
│       ├── workspace_scanner.py
│       ├── sheet_preview.py
│       ├── column_analyzer.py    # analyze_column + find_join_overlap
│       ├── table_merger.py
│       ├── pivot_runner.py
│       └── chart_renderer.py
└── src/                       # React renderer
    ├── main.tsx
    ├── App.tsx                # 主畫面 + agent 事件處理
    ├── index.css              # Tailwind v4 + shadcn tokens（淺色 + 藍色主調）
    ├── global.d.ts            # window.ipc 型別
    ├── types/agent.ts         # Message / AgentEvent / ToolCall 共用型別
    ├── lib/utils.ts           # cn() helper
    ├── hooks/useConfig.ts     # ~/.claude-worker/config.json 讀寫
    └── components/
        ├── SettingsDialog.tsx
        ├── AskUserDialog.tsx
        ├── ToolCallCard.tsx
        ├── Markdown.tsx       # react-markdown 薄包裝
        └── ui/{button,input,dialog}.tsx
```

---

## 怎麼跑

```bash
cd app
./start.sh
```

首次執行：
1. `npm install`（1–2 分鐘）
2. `python3 -m venv python/.venv && pip install -r python/requirements.txt`（1–2 分鐘）
3. `npm run dev` → 啟 Vite (port 9173) + Electron

之後跑只有步驟 3。Ctrl+C 會殺掉兩個 process。

**前提**：
- Node 20+
- Python 3.11+
- Ollama daemon 在跑
- Ollama 有下載支援 tool calling 的 model（`ollama pull gpt-oss:20b` / `gemma3:e4b` / `llama3.1:8b`）

---

## 架構概覽

```
使用者訊息
  ↓
App.tsx → window.ipc.invoke("agent:run", ...)
  ↓
main.ts → runAgent(win, req)
  ↓
agent/runner.ts
  ├─ system prompt = [role + skills（parsed SKILL.md body）+ 專案路徑]
  ├─ 串流呼叫 Ollama（tools=toolsForOllama()）
  │    ├─ 邊讀 NDJSON chunk 邊 emit assistant_delta
  │    └─ tool_calls 在最後一個 chunk 一次給齊
  ├─ 執行 tool（fuzzy auto-correct 處理 LLM 打錯名字）：
  │    ├─ Python tool → python-bridge → worker.py
  │    └─ ask_user → emit ask_user_request + 等 Promise resolve
  ├─ 迴圈最多 10 次
  └─ 沒 tool_calls → emit done
        ↓
events 透過 webContents.send → UI 即時渲染
```

### 關鍵設計

- **Backend 是唯一 writer**：所有檔案輸出都在 Python tool 裡完成
- **產出永遠寫新檔**：`outputs/master_<timestamp>.xlsx` / `pivots_*` / `charts/*.png`，不覆寫原始
- **Tool result 截斷**：超過 3500 字會截掉再餵回 LLM（避免 context 爆）
- **Fuzzy auto-correct**：LLM 常打錯工具名（如 `list_files`），runner 會用字元重疊 + token overlap 自動對應到最接近的真實工具

---

## 工具與 Skill

### 9 個工具

| # | 工具 | 用途 |
|---|---|---|
| 1 | `list_project_excels` | 遞迴掃專案下 .xlsx/.xlsm |
| 2 | `inspect_excel` | 看分頁/欄位/列數/合併儲存格/公式 |
| 3 | `preview_sheet` | 深看某分頁前 N 列 + dtype |
| 4 | `analyze_column` | 單欄統計 + key_candidacy 判斷 |
| 5 | `find_join_overlap` | 比對兩欄重疊率（驗證 join key） |
| 6 | `merge_tables` | pandas merge → `outputs/master_*.xlsx` |
| 7 | `run_pivot` | pivot_table → `outputs/pivots_*.xlsx` |
| 8 | `render_chart` | pivot → PNG |
| 9 | `ask_user` | 發 dialog 給使用者等答 |

### 2 個 Skill（Claude Skills SKILL.md 格式）

每個 skill 一個資料夾 + `SKILL.md`，帶 YAML frontmatter：

```yaml
---
name: data-analysis
description: 當使用者任務涉及 Excel 資料處理時遵循。
---

# Data Analysis Workflow
...
```

`skills.ts` 的 `parseSkillMd()` 用 regex 拆 frontmatter / body。`description` 留在 registry（未來做 `loadSkill` 會用），`content` 送進 system prompt。

新增 skill：
1. 建 `electron/agent/skills/<new-name>/SKILL.md`（帶 frontmatter）
2. 在 `skills.ts` import 並加進 `SKILLS` 陣列

---

## 新增工具

**Python side**：
1. 在 `python/tools/` 新增 `.py` 檔，export 一個函式
2. 在 `python/worker.py` import 並註冊到 `TOOLS` dict

**Electron side**：
3. 在 `electron/agent/tools.ts` 的 `TOOLS` 陣列加一筆 `ToolDefinition`：
   - `name` / `description` / `input_schema`（給 LLM 看，Ollama tools API 格式）
   - `execute` 通常就是 `callTool("tool_name", args)`

---

## 設定檔

| 路徑 | 內容 |
|---|---|
| `~/.claude-worker/config.json` | 使用者設定（Ollama host/model、專案路徑） |
| `<專案路徑>/outputs/` | agent 產出（Excel / PNG） |

---

## 打包（未實作）

`package.json` 已備 `dist` script 但尚未測試。未來可用 `electron-builder` 產 `.app` / `.exe` / `.deb`。
