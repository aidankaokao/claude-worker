# 資料分析 Agent 桌面 app — 可行性報告

> 場景：離線桌面 app，讓 agent 讀多個 Excel → 組總表 → 做樞紐與圖表 → 套模板產出 PPT，過程中可問使用者。
> 約束：純本地 LLM（Ollama gemma3:27b / gpt-oss:20b）、React + TS + Vite + shadcn。
> 參考：`docs/open-claude-cowork-analysis.md`、`docs/rowboat-analysis.md`。

---

## TL;DR

**可行，但要換個想法**：本地 LLM 能力有限，這個場景恰好是它可以勝任的——因為**絕大部分工作是確定性的（Excel、樞紐、PPT），不是 LLM 擅長的「創造」**。LLM 只需要當「指揮」（決定欄位映射、下 pandas 指令、決定 slide 對應），真正的資料處理交給 Python 工具鏈。只要架構分層正確、遇到不確定就問使用者，gemma3:27b 這個等級就夠用。

**建議做法**：Fork Rowboat 的 Electron + AgentRuntime 骨架，換掉 Gmail/Calendar 整合層，加上 Python bridge（pandas / python-pptx）與 data-analysis skills。**不要從零寫**。

**時程預估**：MVP 3–4 週，生產可用 2–3 個月（一人全職）。

**最大風險**：PPT 模板與資料邏輯的複雜度——這不是技術風險，是**使用者的 PPT 模板必須改成「具名 placeholder」格式**，否則 agent 沒辦法穩定填入。

---

## 1. 場景拆成 6 個子能力

| # | 子能力 | 工具 | LLM 介入程度 |
|---|---|---|---|
| A | 讀多個 Excel / 分頁 → 合成總表 | pandas, openpyxl | 低（只決定欄位映射） |
| B | 依 VLOOKUP 邏輯做跨表 join + 公式 | pandas merge + 自寫函式 | 低（決定 key column） |
| C | 樞紐分析（多個，散落各分頁） | pandas.pivot_table | 中（決定 index/columns/values/aggfunc） |
| D | 圖表產生（bar / line / pie…） | matplotlib / plotly → PNG | 中（決定類型 + 標題） |
| E | 套 PPT 模板輸出（多張 slide） | python-pptx | 中（決定哪張 slide 放什麼） |
| F | 特殊欄位分類（A+B 文字 → C 類別） | 嵌入模型 + few-shot LLM | **高**（LLM 主導，邊界情境要問） |

這 6 項都獨立可做。A–E 都是**規則明確的工程題**，LLM 的負擔主要在 F。

---

## 2. 本地 LLM 能力真實評估

### gemma3:27b / gpt-oss:20b 能做什麼
- ✅ 理解中文 + 英文混合指令
- ✅ 簡單 tool calling（1–3 個參數，有明確結構）
- ✅ 改寫、摘要、翻譯、分類（類別少時）
- ✅ 讀小段上下文（<32K token 還算穩）

### 它們做不好什麼
- ❌ 一次性規劃整個 10 步工作流（走著走著會忘記目標）
- ❌ 產生複雜 JSON（巢狀、選項多、schema 嚴格）
- ❌ 收到錯誤時自己修正（容易再錯）
- ❌ 長上下文推理（>64K 後注意力顯著下滑）
- ❌ 當 LLM 跑路由／分類器時的一致性（同一個問題問兩次可能答不同）

### 硬體門檻（很重要）
| 模型 | 需要記憶體 | 合理機器 |
|---|---|---|
| gpt-oss:20b（Q4） | 14–16GB | MacBook Pro M3 Max 36GB / RTX 4090 24GB |
| gemma3:27b（Q4） | 18–20GB | Mac Studio M2 Max 64GB / RTX 4090 24GB |
| gemma3:27b（Q8） | 30GB+ | Mac Studio M2 Ultra 128GB / 2×RTX 4090 |

**建議**：先用 Q4 量化版跑 20B，MVP 驗證流程；正式版再升 27B Q4。硬體不夠就先用 20B。

---

## 3. 技術可行性逐項

### A. Excel 讀取 + 總表組合（難度：低）
**工具**：pandas `read_excel()` + `openpyxl`。

**實作概念**：
- Agent 先 `list_files(project_dir)` → 看到有哪些 Excel
- 對每個檔案/分頁呼叫 `preview_excel(path, sheet, rows=10)` → 把前 10 列 + 欄位名回傳給 LLM
- LLM 決定：「這些檔案的 `訂單編號` 欄可以當 key，把 A 檔的 `客戶` 欄 join 到 B 檔」
- 產生 pandas 操作指令（不是自由 Python 程式碼，是預定義函式呼叫）

**LLM 介入點**：只在「欄位映射決策」這一步。實際合併全是 pandas，不會出錯。

**風險**：Excel 有合併儲存格、手工公式、空白列。→ **寫一個 `normalize_excel` 前處理工具**統一處理。

### B. VLOOKUP 邏輯 + 欄位公式（難度：低–中）
pandas `merge(how='left', on='key')` 就是 VLOOKUP。

**棘手的地方**：Excel 公式（`=IF(A>0, A*1.05, A)`）。

**策略**：**不重算公式，直接讀 openpyxl 的已計算值**。檔案開啟時 Excel 已算完，openpyxl 的 `data_only=True` 可以讀到值。這比試圖把公式翻譯成 pandas 穩 100 倍。

### C. 樞紐分析（難度：低）
`pandas.pivot_table(df, index=..., columns=..., values=..., aggfunc=...)` 一行搞定。

**LLM 介入點**：決定四個參數。這是 LLM 最擅長的「從選項裡挑」任務。

**實作小技巧**：給 LLM 的提示裡**列出所有欄位 + 每個欄位的 dtype + 3 個樣本值**，它選出來的參數會準很多。

### D. 圖表產生（難度：低–中）
用 **matplotlib** 或 **plotly** 產 PNG。**不要產 interactive HTML，太難塞 PPT**。

**圖表類型決策流程**：
1. LLM 看樞紐結果的 shape（幾個 index、幾個 value column）
2. 依規則挑類型：1 個 value + 少類別 → bar；時間序列 → line；比例 → pie
3. 產 matplotlib 呼叫 → PNG 存到暫存檔

**風險**：中文字型。→ **預裝 Noto Sans CJK，matplotlib 設定 `font.family='Noto Sans CJK TC'`**。

### E. PPT 生成（難度：中）

**核心策略**：**模板驅動，不是自由生成**。

PPT 模板事先準備好，每個 placeholder 命名：
```
slide_01: title_page
  - {{REPORT_TITLE}}
  - {{REPORT_DATE}}
slide_02: summary
  - {{SUMMARY_BULLETS}}
  - {{SUMMARY_CHART_1}}
slide_03: detail_analysis
  - {{ANALYSIS_TITLE}}
  - {{ANALYSIS_CHART}}
  - {{ANALYSIS_CAPTION}}
```

用 **python-pptx** 讀模板 → 找 placeholder → 填入文字/圖片。

**為何不要自由生成**：LLM 要決定「這張 slide 幾公分寬、圖放哪、字多大」根本是災難。模板約束死後，LLM 只需要決定「哪張 pivot 放在哪個 placeholder」——變成純選項問題。

**參考過去 PPT** 的做法：
- 把歷史 PPT 先轉成文字大綱（python-pptx 讀出來）
- 存在 `history/` 資料夾
- 使用者問「做一份像 2024-Q3 那樣的報告」→ embedding 找最近的 → 把它的結構當提示給 LLM

### F. 特殊欄位分類（難度：中，但很關鍵）

使用者提到：**歷史資料中欄位 A + B（文字）→ 欄位 C（分類）是人工判斷的**。這是整個場景最吃 LLM 能力的一塊。

**推薦架構：嵌入檢索 + few-shot 驗證**

1. **建索引**：把歷史資料中的 `(A, B) → C` 用嵌入模型（`nomic-embed-text` 本地跑）編碼，存成向量
2. **新資料來了**：先 embed，找 top-5 最相似的歷史記錄
3. **Few-shot prompt**：把這 5 筆作為範例 + 新的 A/B 丟給 LLM
4. **LLM 回覆**：分類 + 信心分數
5. **信心 < 閾值 → ask-human**

**為何這樣做**：
- 純 few-shot 會受 prompt 長度限制，且沒有學習累積
- 純 embedding nearest-neighbor 對模糊分類不夠
- 混合法 = 嵌入縮範圍（便宜又快）+ LLM 判斷（有彈性）+ 人工介入（兜底）

這個模式在 Rowboat 的 `note_creation` agent 也見過類似思路。

### G. Ask-human 流程（難度：低，但不可省）

**Rowboat 的 `tool-permission-request` event 可以直接抄**：
- Agent 遇到不確定（分類信心低、欄位映射模糊、PPT slide 選擇不明）
- 發 `ask-human` event 到 UI
- UI 彈問題 + 選項（或開放文字）
- 使用者回答 → 寫回 event → agent 繼續

**要做好的細節**：
- 問題要具體（「欄位 `訂單日期` 的格式有 `2024-01-15` 也有 `1/15`，用哪種？」）
- 要有「不知道／你決定」選項
- 紀錄使用者的回答，同樣情境下次不再問（per-project 記憶）

---

## 4. 怎麼彌補本地 LLM 的不足（核心策略）

### ① 確定性優先，LLM 只做「選擇」
寫 python 能做的絕不叫 LLM 產生 code。LLM 的輸出限制成「選哪個選項」「填哪個欄位」「給哪個參數」。

### ② 強制結構化輸出
- **llama.cpp grammar**（gguf 模型可用）：`format: { type: 'json_schema', schema: {...} }`
- Ollama 也支援 `format: 'json'`
- 最好配合 **Zod schema validation**——收到 LLM 回覆立刻驗，不符合就 retry

### ③ Step-by-step，禁止一次性規劃
每一步：
```
LLM 輸出 → 驗證（schema / 範圍） → 執行工具 → 把結果餵回 LLM → 下一步
```
**絕不讓 LLM 一次吐出 10 步計畫再執行**。中途會忘記狀態。

### ④ Ask-human 低門檻
寧可問 5 次不問 3 次。本地 LLM 信心分數不可信，**有疑慮就問**，不要賭。

### ⑤ 多模型分工
- **20B 當路由/分類器**：快、便宜、夠用
- **27B 當主推理**：決定欄位映射、寫文字敘述
- **nomic-embed-text / bge-m3**：嵌入檢索
- 這招在 Rowboat 叫 `knowledgeGraphModel` 分層，**值得抄**

---

## 5. 架構建議：Fork Rowboat，別從零寫

### 要直接抄的（已證實可行）
| 子系統 | Rowboat 位置 |
|---|---|
| Electron + React + Vite 骨架 | `apps/x/` 整個結構 |
| Agent 單迴圈執行器 | `packages/core/src/agents/runtime.ts` |
| Event-sourced runs（JSONL 存檔） | `packages/core/src/runs/` |
| Skill 動態 loadSkill 模式 | `packages/core/src/application/assistant/skills/` |
| Ollama provider | `packages/core/src/models/models.ts`（switch 裡有 ollama case） |
| Tiptap markdown workspace | `apps/renderer/src/extensions/` |
| Event bus + IPC 合約 | `packages/shared/src/ipc.ts` |
| Backend 單一 writer invariant | 全專案的設計哲學 |

### 要換掉的
| 原本 | 換成 |
|---|---|
| Gmail/Calendar sync | 檔案 watcher 監看 `project/data/` 資料夾 |
| 知識圖譜（Markdown vault） | 單專案工作區（每案一個資料夾） |
| 13 個 skill | 6–8 個 data-analysis skill |
| Composio / Exa 整合 | 拿掉（離線環境不需要） |
| 雲端 LLM provider | **只留 Ollama**，設定檔預設 |

### 要從零加的
- **Python runtime bridge**：Electron 生 Python subprocess 跑 pandas / matplotlib / python-pptx。建議用 `child_process.spawn` + JSON-RPC over stdio，模式跟 Rowboat 現有的 tool execution 相容
- **模板系統**：PPT template 要有 `{{PLACEHOLDER}}` 規範 + 驗證器
- **Teach-by-example 分類器**：embedding + SQLite（存向量）+ few-shot prompt builder
- **UI 換 shadcn**：Rowboat 用 Radix raw，shadcn 建在 Radix 上，替換成本低

### UI 三欄建議
沿用 Rowboat 的三欄但語意換掉：
```
┌────────────┬────────────────────────┬──────────────┐
│ 專案檔案樹   │  工作區（Markdown 筆記 │ Agent 聊天區   │
│ data/       │  + Excel/PPT 預覽）    │ 含工具卡片     │
│ templates/  │                         │ + ask-human   │
│ history/    │                         │   浮出 dialog │
└────────────┴────────────────────────┴──────────────┘
```

---

## 6. 必要的 Skill 清單（建議起手 6 個）

| Skill | 做什麼 | 優先級 |
|---|---|---|
| `excel-inspector` | 列檔案、讀 schema、預覽前 N 列 | P0 |
| `build-master-table` | 多表 merge + 欄位對應 | P0 |
| `run-pivot` | 執行樞紐並產出 DataFrame | P0 |
| `render-chart` | DataFrame → PNG | P0 |
| `assemble-ppt` | 填入模板 placeholder | P0 |
| `classify-with-examples` | embedding + few-shot 分類 | P1 |
| `ask-user` | 發 ask-human event 阻塞等回答 | P0（跨 skill 共用） |
| `history-search` | 找過去類似 PPT 當參考 | P1 |

**Skill 檔案格式建議**：學 Rowboat 的 `skill.ts`，每個 skill 是一段結構化 Markdown + YAML schema，而不是使用者 `skills/file-processor.md` 那種 10 行流水帳——那份只是工作流程的**風格示意**，不是架構。

---

## 7. 核心風險與解法

| # | 風險 | 嚴重度 | 解法 |
|---|---|---|---|
| 1 | LLM 規劃時跑飛（進 loop、忘目標） | 高 | Step limit + 每步驗證 + 短 context |
| 2 | 欄位映射錯誤（merge 錯對象） | 高 | 顯示前 10 筆讓使用者核對，不自動執行 |
| 3 | PPT 模板不相容 | 中 | 規定 placeholder 命名，寫 lint 工具 |
| 4 | Excel 公式邏輯無法重現 | 中 | 不重算，讀 openpyxl cached value |
| 5 | 圖表中文字型亂碼 | 低 | 預裝 Noto Sans CJK + 設定 matplotlib |
| 6 | 27B 跑不動使用者機器 | 中 | 支援 20B 退 + 明確硬體需求表 |
| 7 | Ollama 不穩定（掛掉、超時） | 低–中 | Health check + retry + 錯誤明確回饋 |
| 8 | 特殊分類邊界情境分錯 | 中 | 低信心 → ask-human，學習紀錄起來 |
| 9 | 使用者期望 vs LLM 實際能力落差 | 高 | **前三週就跑完一個真實案例給使用者看** |

**風險 #9 是最容易被低估的**：使用者心裡可能想像「agent 什麼都自動」，但其實需要一堆 ask-human。**早期 demo 要誠實呈現這點**，別到 Month 3 才發現使用者不接受。

---

## 8. 開發路線圖（一人全職 12 週）

### Week 1–2：骨架
- Fork Rowboat，砍掉 Gmail/Calendar/Composio/Exa
- 整合 Ollama + shadcn UI
- Python bridge（subprocess + JSON-RPC）跑得起來
- 最小閉環：使用者發訊息 → LLM 回覆 → 顯示

### Week 3：Skill #1（Excel → 總表）
- `excel-inspector` + `build-master-table` 兩個 skill
- Ask-human 流程實作
- 單一 Excel 檔能穩定合成總表

### Week 4：Skill #2（總表 → 樞紐 → 圖表 → PPT）
- `run-pivot`、`render-chart`、`assemble-ppt`
- 選一個**固定 PPT 模板**走通
- **這週結束可以跑一個完整案例**（重要 milestone）

### Week 5–6：分類器 + 歷史參考
- `classify-with-examples`
- 嵌入索引 + SQLite 存儲
- `history-search`（找過去類似 PPT）

### Week 7–8：穩定性
- 錯誤處理、retry、timeout
- 結構化輸出 schema validation
- 跟真實使用者做一輪測試

### Week 9–10：第二、三個案例
- 不同類型的 Excel 結構、不同 PPT 模板
- 追加缺的小工具（normalize_excel、date parser…）

### Week 11–12：打磨 + 打包
- electron-builder 產出 `.app` / `.exe` / `.deb`
- Ollama 模型自動下載引導
- Onboarding 教學（怎麼準備模板、怎麼下指令）

---

## 9. 硬體與授權

### 硬體最低配
- **開發**：任何 MBP M2/M3 + 16GB 即可寫 code
- **跑 agent**：Mac Studio M2 Max 64GB / M3 Max MBP 36GB / PC + RTX 4090 24GB
- **使用者端**：同上。**要記得跟使用者確認他的機器配置**。

### 軟體授權
全開源可用：
- Electron（MIT）、React/Vite/Tailwind/shadcn（MIT）
- Rowboat `apps/x`（MIT，但要保留 attribution）
- Ollama（MIT）、gemma3（Gemma license，商業可用）、gpt-oss（Apache 2.0）
- pandas / matplotlib / python-pptx（BSD / MIT）

**唯一注意**：Rowboat 有品牌商標，fork 後自己 rename 不可以叫 Rowboat。

---

## 10. 你必須先決定的 5 件事

| # | 決策 | 建議 | 影響 |
|---|---|---|---|
| 1 | PPT 圖表要 PNG 貼圖還是 live Excel 連結？ | **PNG 強烈建議** | live 連結會花你多 1 個月且經常失效 |
| 2 | 歷史 PPT + 模板總共有幾份？ | < 50 可直接塞 LLM；> 100 必走 embedding | 影響第 5–6 週的設計 |
| 3 | 離線是硬約束還是偏好？ | 硬約束 → 本報告方案；偏好 → 可加雲端 fallback | 偏好的話成功率會高很多 |
| 4 | 單使用者還是多人共用？ | MVP 做單人即可 | 多人會多 2–3 週（共享模板、權限） |
| 5 | Fork Rowboat 還是從零寫？ | **Fork** | 從零寫 = +6 週且風險大增 |

---

## 11. 關於你提供的 skills 資料夾

你放的 `skills/file-processor.md` 只有 10 行，是**個人工作流程範本**，不是可用的 skill 架構。它傳達的是「你想要什麼風格的工作流描述」這件事，但距離真正可執行的 skill 差得遠：沒有 tool schema、沒有 ask-user 流程、沒有 state 管理、沒有錯誤處理。

**真正的 skill 架構範本**請看：
`reference/rowboat/apps/x/packages/core/src/application/assistant/skills/tracks/skill.ts`

那是 ~300 行的 `String.raw` template，內含：
- Canonical schema（自動從 Zod 產生）
- 觸發時機說明（給 LLM 看的）
- 插入位置規範
- Copilot 應主動建議的情境
- 範例

**你的 skill 檔案格式請直接抄這個**。

---

## 12. 結論與下一步

### 結論
- **技術上可行**，本地 LLM 能力雖有限，但這個場景的 LLM 工作量本來就小（指揮 + 對話，不是創造）
- **不要從零寫**，fork Rowboat 省 6 週起跳
- **PPT 模板是最大的產品設計重點**——這不是工程問題，是**規範問題**，你要先把模板格式定下來
- **Ask-human 是功能不是 bug**——接受這點後，整個設計會變順
- **12 週一人全職**到可用版本，前 4 週就能跑完一個真實案例

### 你接下來最該做的三件事
1. **挑一個真實案例**（你過去做過的一份 Excel → PPT 流程），把 Excel + 歷史 PPT + 模板都準備好。**這個案例就是 Week 4 的驗收目標**。
2. **把那份 PPT 模板改成具名 placeholder 格式**，跑過一遍。這一步做完 80% 的產品就穩了。
3. **決定硬體**：你（或目標使用者）手上有什麼規格的機器？這決定 LLM 可以用多大。

想動手的話，下一輪對話開頭先回答這三題，我就能協助起手。

---

## 附：要深入哪段可以直接翻以下檔案

| 需要的細節 | 去哪看 |
|---|---|
| Rowboat 完整架構 | `docs/rowboat-analysis.md` |
| Open-Claude-Cowork 的 Electron 骨架 | `docs/open-claude-cowork-analysis.md` |
| Rowboat agent runtime | `reference/rowboat/apps/x/packages/core/src/agents/runtime.ts` |
| Skill 檔案格式範例 | `reference/rowboat/apps/x/packages/core/src/application/assistant/skills/tracks/skill.ts` |
| Ollama provider 設定 | `reference/rowboat/apps/x/packages/core/src/models/models.ts` |
| Event bus + ask-human event | `reference/rowboat/apps/x/packages/core/src/application/lib/bus.ts` |
| Builtin tool 寫法 | `reference/rowboat/apps/x/packages/core/src/application/lib/builtin-tools.ts` |
| Track Block 完整設計（靈感來源） | `reference/rowboat/apps/x/TRACKS.md` |
