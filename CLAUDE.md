# CLAUDE.md — Claude Worker 專案指引

> 這份文件給未來的 Claude Code session 讀：快速理解這個 repo 在做什麼、目前進度、怎麼跑、怎麼測。

---

## 專案是什麼

**Claude Worker** 是一個本地優先的資料分析 agent 桌面 app：把多份 Excel 合成總表、跑樞紐、產圖表、填 PPT 模板輸出報告。底層 LLM 用 Ollama 本地跑（不送雲端）。

核心理念：**確定性工作用 Python（pandas/openpyxl/python-pptx），LLM 只做選擇判斷 + 對話**。

---

## Repo 結構

```
claude-worker/
├── CLAUDE.md                 # 本檔
├── docs/                     # 分析文件
│   ├── open-claude-cowork-analysis.md
│   ├── rowboat-analysis.md
│   └── feasibility-data-analysis-agent.md
├── reference/                # 參考專案（只讀，不動）
│   ├── Open-Claude-Cowork/   # Claude Code GUI 包裝
│   └── rowboat/              # Local-first AI coworker (YC S24)
├── mock_data/                # 模擬測試資料
│   ├── 01_生產異常紀錄.xlsx   # 200 筆異常（混亂日期格式）
│   ├── 02_設備主檔.xlsx       # 30 台設備（含合併儲存格）
│   ├── 03_產線主檔.xlsx       # 10 條產線（含 Excel 公式）
│   ├── 04_整理總表與分析.xlsx # 手動整理的參考答案
│   ├── 05_報告模板.pptx       # PPT 模板（具名 {{TOKEN}}，使用者改過母片）
│   ├── 06_填好的範例.pptx     # 範例產出
│   ├── generate.py            # 重建 mock_data 用
│   └── README.md
└── app/                      # ★ 專案主體：Electron 桌面 app
    ├── start.sh              # 一鍵啟動
    ├── electron/             # 主行程 + preload + python-bridge + agent/
    ├── python/               # Python tool 實作 + worker.py + .venv/
    └── src/                  # React renderer（shadcn UI）
```

詳細 app/ 結構見 `app/README.md`。

---

## Stack（app/）

- **Electron 33** + **Vite 6** + **React 19** + **TypeScript 5.7**
- **Tailwind 4** + **shadcn/ui**（new-york）+ **lucide-react**
- **Ollama** 本地 LLM（gemma3:27b、gpt-oss:20b、gemma3:e4b 實測可工具呼叫）
- **Python 3.11+** + pandas / openpyxl / python-pptx / matplotlib（auto-venv）
- **react-markdown + remark-gfm** 渲染回覆

---

## Agent 架構

```
使用者訊息
  ↓
App.tsx → window.ipc.invoke("agent:run", ...)
  ↓
electron/main.ts → runAgent(win, req)
  ↓
electron/agent/runner.ts
  ├─ system prompt = [role + 3 skills + 專案路徑]
  ├─ 串流呼叫 Ollama（tools=toolsForOllama()）
  │    ├─ 邊讀 NDJSON chunk 邊 emit assistant_delta
  │    └─ chunk.message.tool_calls 最後一次給齊
  ├─ 若 tool_calls：
  │    ├─ findTool(name).execute(args, ctx)
  │    │    ├─ Python tool → python-bridge → worker.py
  │    │    └─ ask_user → emit ask_user_request + 等 Promise resolve
  │    └─ emit tool_call_{start/end/error}
  ├─ 迴圈最多 10 次
  └─ 沒 tool_calls → emit done
```

### 關鍵不變量
- **Backend 是唯一 writer**：所有檔案輸出都在 Python tool 裡
- **產出永遠寫新檔**：merge/pivot/chart/PPT 都加 timestamp，不覆寫原始
- **Tool result 截斷**：> 3500 字會截掉再餵回 LLM（避免 context 爆）

---

## 當前工具與 skill

### 9 個工具

| # | 工具 | 用途 |
|---|---|---|
| 1 | `list_project_excels` | 遞迴掃專案下 .xlsx/.xlsm |
| 2 | `inspect_excel` | 快看分頁/欄位/列數/合併儲存格/公式 |
| 3 | `preview_sheet` | 深看某分頁前 N 列 + dtype |
| 4 | `analyze_column` | 單欄統計 + key_candidacy 判斷 |
| 5 | `find_join_overlap` | 比對兩欄重疊率（驗證 join key） |
| 6 | `merge_tables` | pandas merge → `outputs/master_*.xlsx` |
| 7 | `run_pivot` | pivot_table → `outputs/pivots_*.xlsx` |
| 8 | `render_chart` | pivot → PNG（bar/stacked_bar/line/pie） |
| 9 | `ask_user` | 發 dialog 給使用者等答 |

（PPT 生成功能未測試通過，已從本 reference 移除；如需可自行實作 `pptx_filler` tool + 對應 skill）

### 2 個 skill — Claude Skills SKILL.md 格式

每個 skill 一個資料夾，內含一份 `SKILL.md`，帶 YAML frontmatter：

```
app/electron/agent/skills/
├── data-analysis/SKILL.md        # 總覽原則 + 工具清單
└── build-master-table/SKILL.md   # 合併流程（key 驗證 + ask_user 確認）
```

SKILL.md 格式範例：
```yaml
---
name: data-analysis
description: 核心 skill。當使用者任務涉及 Excel 資料處理時遵循。
---

# Data Analysis Workflow
...Markdown 內容...
```

`skills.ts` 用 regex 解析 frontmatter，把 `name` / `description` 進 registry，`content` 送 LLM。目前所有 skill 是 always-on（載進 system prompt），未來可改成 `loadSkill` 動態載入（只把 description 進 catalog，LLM 有需要才呼叫 tool 拉 content）。

---

## 設定與檔案位置

| 內容 | 位置 |
|---|---|
| 使用者設定 | `~/.claude-worker/config.json` |
| Python venv | `app/python/.venv/`（start.sh 自動建） |
| node_modules | `app/node_modules/`（start.sh 自動裝） |
| Vite port | 9173（避讓 5173） |
| Agent 產出 | `<專案路徑>/outputs/` |

---

## 怎麼跑

```bash
cd app
./start.sh
```

首次跑：裝 npm 依賴 + 建 Python venv + 裝 pip 依賴（3–4 分鐘，之後會快）。

前提：Node 20+、Python 3.11+、Ollama daemon 跑中、已下載 tool-calling 可用 model。

---

## 當前進度

### ✅ 已可用
- Electron 視窗、淺色藍主題、sidebar + 主區雙欄
- 設定 dialog（Ollama endpoint + model 選擇）
- 專案資料夾選擇
- Agent loop + streaming LLM 回覆
- Ollama tool calling
- 工具呼叫卡片 UI（可展開）
- Markdown 渲染（GFM：表格 / bullet / code / bold）
- Ask-user 雙向流程（dialog 阻塞）
- 11 個工具 + 3 個 skill

### 🚧 未做（之後 iteration）
- Stop / abort agent 按鈕
- 對話歷史持久化
- Multi-project workspaces
- Teach-by-example 分類 skill
- 打包 `.app` / `.exe`

---

## 給未來 Claude 的風格提示

- 使用者偏好**白話但簡潔**，帶判斷不只列事實
- 對話主要**繁體中文**
- **不要自行動手 git commit / push**，除非明確被要求
- 工具 = `snake_case`；skill = `kebab-case`
- Skill 內容用 Markdown + 表格 + 步驟編號，避免大段散文
- 本地 LLM skill-following 極限有限——若 agent 跳過某步驟，先提醒使用者這是 model 本身限制
- 使用者已測試串流回覆 + tool calling 正常（model: gemma3:e4b）

---

## 參考文件

- 可行性分析：`docs/feasibility-data-analysis-agent.md`
- Rowboat 架構（靈感來源）：`docs/rowboat-analysis.md`
- Open-Claude-Cowork Electron 骨架：`docs/open-claude-cowork-analysis.md`
