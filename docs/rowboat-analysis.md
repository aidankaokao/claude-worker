# Rowboat 參考專案分析

> 目的：用白話說清楚這份參考專案在做什麼、怎麼做的。可行性評估留到使用者給出場景後再補。
> 原始碼位置：`reference/rowboat/`
> 專案定位：Rowboat Labs（YC S24）的開源 AI 同事（local-first AI coworker）

---

## 一句話總結

**Rowboat 是一個把你的工作全部「攤開在本地 Markdown 筆記庫」的 AI 同事桌面 app**——它持續從 Gmail、Google Calendar、會議記錄、語音備忘錄抓資料，自動整理成 Obsidian 相容的知識圖譜，然後讓 AI 以這個累積的長期記憶為基礎，幫你做會議準備、寫信、產簡報、追蹤某個人或專案的動態。

跟「每次對話都要重新解釋背景」的 ChatGPT / Claude 不同，**Rowboat 的 AI 知道你在做什麼**，因為這個資料它自己一直在讀、一直在寫。

---

## 它想解決什麼問題

| 痛點 | Rowboat 的解法 |
|---|---|
| AI 不認識你的同事、專案、決策史，每次都要重新貼背景 | 把所有 context 預先整理成 Markdown 筆記庫，AI 隨時讀得到 |
| 各家 AI 工具的「記憶」都藏在黑盒子裡，你沒法檢視或編輯 | 全部是純 Markdown + backlinks，用 Obsidian 也能開 |
| 資料都傳雲端不放心 | Local-first，可完全離線（搭 Ollama） |
| 想做「每天早上幫我整理一份客戶動態」這種 Always-on 任務 | 創新的 **Track Blocks**（下面會講） |
| RAG 每次都 cold start，上下文斷斷續續 | 改成「長期累積記憶」模型——context 隨時間複利 |

---

## Monorepo 結構（先釐清，有點複雜）

`reference/rowboat/` 其實包了**兩個不同年代的產品**：

```
rowboat/
├── apps/
│   ├── x/          ← 目前主力產品（本次分析重點）
│   │               桌面 app、local-first、知識圖譜
│   ├── rowboat/    ← 舊版：Next.js 多 agent builder SaaS
│   │               用 MongoDB + Redis + Qdrant 向量庫
│   ├── rowboatx/   ← 另一個 Next.js 前端（過渡？）
│   ├── cli/        ← CLI 工具
│   ├── python-sdk/ ← Python SDK
│   ├── docs/       ← 文件站
│   └── experimental/
```

官方的 `CLAUDE.md` 明白寫「focus is apps/x」，`README.md` 也只介紹 apps/x。`docker-compose.yml` 裡還留著舊版 SaaS 那一堆服務（rowboat_agents、copilot、rag-worker、jobs-worker、twilio_handler…），但**大半都已被註解掉**——看起來公司從「Multi-Agent Builder SaaS」轉軸成「Local-First Personal Coworker Desktop App」。

**以下分析全部聚焦在 `apps/x`**，即目前主力的 Electron 桌面 app。

---

## 技術棧（apps/x）

| 層 | 技術 |
|---|---|
| 桌面殼 | Electron 39 |
| 前端 | React 19 + Vite 7 + Tailwind 4 + Radix UI |
| 編輯器 | **Tiptap**（+ 10+ 個客製 node 擴充） |
| 主行程 | TypeScript + esbuild bundle |
| AI | **Vercel AI SDK**（支援 OpenAI / Anthropic / Google / OpenRouter / Ollama / LM Studio / AI Gateway） |
| 搜尋 | **ripgrep** + 純檔案系統（**沒有向量庫**） |
| DI 容器 | awilix |
| 打包 | Electron Forge + esbuild（單檔 CJS bundle 解決 pnpm symlink 地雷） |
| 語音 | Deepgram（STT）+ ElevenLabs（TTS） |
| 擴展 | MCP servers + Composio + Exa 搜尋 |

**結構**是巢狀 pnpm workspace：
- `apps/x/apps/main`（Electron 主行程）
- `apps/x/apps/renderer`（React UI）
- `apps/x/apps/preload`（IPC bridge）
- `apps/x/packages/shared`（型別、zod schema、IPC 合約）
- `apps/x/packages/core`（業務邏輯：AI、OAuth、MCP、Knowledge、Tracks）

---

## 架構全圖

```
┌──────────────── Renderer（React + Tiptap）──────────────┐
│ Sidebar(檔案樹)  ←→ 編輯器(多分頁)  ←→ Copilot 側邊聊天   │
│        Cmd+K(搜尋/提問/跳轉)、Track Modal、Voice UI       │
└───────────────────── window.ipc ────────────────────────┘
                             ↕  IPC（Zod 合約，~50 條 channel）
┌───────────────── Main Process（Node）────────────────────┐
│  AgentRuntime（單 agent loop、event-sourced）             │
│  ├─ Copilot skills × 13（tracks, emails, meetings, ...）  │
│  ├─ Builtin tools × 40+（workspace, MCP, search, ...）    │
│  └─ LLM Provider Factory（BYOM）                          │
│                                                           │
│  Track 系統（殺手級）                                      │
│  ├─ Scheduler loop（15s）  → cron/window/once            │
│  ├─ Event processor（5s）  → 兩段式 LLM routing          │
│  └─ Track-run agent → 改寫 markdown target 區塊           │
│                                                           │
│  Sync workers（全都每 5~30 分鐘跑一次）                    │
│  ├─ Gmail   → gmail_sync/*.md（增量 History API）        │
│  ├─ Calendar→ calendar_sync/*.json（7 天滾動窗）          │
│  ├─ Fireflies→ Meetings/fireflies/*.md                    │
│  ├─ Granola → Meetings/granola/*.md                       │
│  └─ Voice   → Voice Memos/*.md（Deepgram 轉錄）           │
│      ↓  全部都 createEvent() → events/pending/*.json      │
└───────────────────────────────────────────────────────────┘
                             ↕
                ~/.rowboat/（全部放本機）
           ├─ knowledge/        ← Obsidian vault
           ├─ config/           ← 設定檔（models/OAuth/…）
           ├─ events/pending|done/
           ├─ runs/<id>.jsonl   ← 每次 agent run 的完整 log
           ├─ gmail_sync/, calendar_sync/
```

---

## 核心概念 1：Knowledge Vault（資料層）

整個 app 的心臟是 `~/.rowboat/knowledge/`，一個**普通 Markdown 資料夾**，用 Obsidian 打開毫無違和：

```
~/.rowboat/knowledge/
├── People/
│   └── Sarah Chen.md          ← 每個認識的人一份
├── Organizations/
│   └── Acme Corp.md
├── Projects/
│   └── Acme Integration.md
├── Topics/
│   └── SOC 2.md
├── Meetings/
│   ├── fireflies/
│   └── granola/
├── Voice Memos/
│   └── 2026-04-23/...
└── Today.md                    ← 每日筆記（內含 Track Blocks）
```

**一份 Person 筆記長這樣**：

```markdown
# Sarah Chen

**Email:** sarah@acme.com
**Organization:** [[Acme Corp]]
**Role:** VP Engineering
**Aliases:** Sarah, S. Chen

## Activity
- **2026-02-03** (meeting): 討論 Q2 roadmap…
- **2026-02-10** (email): 她提問 SOC 2 時程…
```

**關鍵設計**：
- **Backlinks 用 `[[Path/Name]]`**（Obsidian wiki-style），純字串，不需資料庫
- **沒有向量庫**——Copilot 要找資料時直接叫 `workspace-grep`（ripgrep）/ `workspace-readFile`
- **Knowledge Index** 在啟動時掃一遍所有 `.md`，抽出 frontmatter 欄位做成 markdown 表格塞給 LLM 當目錄

### 資料怎麼進來

每個 sync worker 都是獨立 loop，抓完資料寫 Markdown 到對應資料夾，然後發一筆 event 到 `events/pending/`：

| 來源 | 頻率 | 增量方式 | 寫到哪 |
|---|---|---|---|
| Gmail | 5 分鐘 | History API（可 fallback 到 7 天全量） | `gmail_sync/*.md`（HTML 轉 Markdown） |
| Google Calendar | 5 分鐘 | 7 天回溯 + 14 天前瞻，全量比對 | `calendar_sync/*.json`（+ 附件 Google Docs 匯出） |
| Fireflies（雲端會議記錄） | 30 分鐘 | 新增才拉 | `knowledge/Meetings/fireflies/` |
| Granola（桌面會議錄音 app） | 5 分鐘 | 讀 Granola 本地 SQLite | `knowledge/Meetings/granola/` |
| 語音備忘錄 | 即時 | Deepgram WebSocket 串流 | `knowledge/Voice Memos/` |

### Entity extraction 怎麼做

**不是 NER、不是 embedding，是叫 LLM 自己整理**：
- 有一個專門的 `note_creation` agent（用便宜的 `knowledgeGraphModel`，例如 Claude Haiku）
- 它讀一封新郵件 → 讀 Knowledge Index → 決定要「更新哪個 Person/Project 筆記」→ 用 `workspace-edit` 工具去改那個 .md 檔
- 使用者可在設定裡選 **strictness**：
  - **High**：只有開會才建新 Person 筆記
  - **Medium**（預設）：個人化的商務郵件會建
  - **Low**：任何真人寄件者都建

結果就是：整個筆記庫是 LLM 慢慢「手寫」出來的，**你隨時可以打開任何 .md 檔改它**——且不會被覆蓋掉（agent 下次更新會讀你改的版本）。

---

## 核心概念 2：Track Blocks（殺手級設計）

這是 Rowboat 最創新的地方，**把 LLM 自動化封裝進 Markdown 語法**。

### 長相

在任何筆記裡寫這段：

~~~markdown
```track
trackId: chicago-time
instruction: 用 12 小時制顯示芝加哥當前時間。
active: true
schedule:
  type: cron
  expression: "0 * * * *"
```

<!--track-target:chicago-time-->
2:30 PM, Central Time
<!--/track-target:chicago-time-->
~~~

上半部是 YAML fence（設定），下半部是 HTML comment 之間的「目標區塊」——**LLM 每次跑完就改寫這一段**。一張筆記可以放 N 個互不相干的 Track。

### 四種觸發方式

| 觸發 | 用途 |
|---|---|
| **手動** | 點 Run 才跑 |
| **Cron** | 精確時間，例如每小時整點 |
| **Window** | 某個時段內跑一次（「早上 9–12 點之間」） |
| **Once** | 未來某時點跑一次，然後就結束 |
| **Event-driven** | 有新郵件/日曆事件符合條件就跑 |

可以組合（一個 Track 可以同時 cron + event）。

### 兩段式 LLM routing（優雅）

當 Gmail 收到新信 → 寫進 `events/pending/<id>.json` → Event processor 每 5 秒掃一次 → 對每筆 event：

**Pass 1（分類器，寬鬆）**：
- 把所有 `eventMatchCriteria` 活著的 Track 批次丟給 LLM
- system prompt 說「寧可報錯（false positive）也不要漏掉」
- 回傳 `candidates: { trackId, filePath }[]`

**Pass 2（agent，嚴格）**：
- 每個 candidate 觸發一次 `track-run` agent
- agent 實際讀內容，決定「這封信真的跟這個 track 有關嗎？」
- 相關才改寫目標區塊；不相關直接放棄

這個設計很聰明：**粗篩用便宜模型省 token，精判用貴模型保品質**。

### 幾個穩健性細節

- **15 秒 scheduler poll** + **5 秒 event poll**
- **2 分鐘寬限期**：app 關機時錯過的排程，**不會補跑**
- **lastRunAt 在開始時就寫入**（不是結束才寫）→ 崩潰也不會 retry storm
- **per-track 並行鎖**：同一 track 同時只能跑一個 run
- **event FIFO**：用 ISO timestamp 當檔名，`sort()` 天然有序
- **Backend 是唯一 writer**：所有 .md 的修改都走 IPC 到主行程，避免 Tiptap 的 autosave 跟 scheduler 搶寫

---

## 核心概念 3：Copilot（主聊天 AI）

### 架構：單 agent loop，不是多 agent

看 `AgentRuntime`（`packages/core/src/agents/runtime.ts`）：
- 使用者送訊息 → 進 queue → 一個 `while(true)` 迴圈
- 每一圈：收集歷史事件 → 叫 LLM 串流 → 如果回了 tool call 就執行 → 繼續下一圈
- 直到沒有 pending tool 才停
- **所有子任務（track run、note_creation、labeling）都是「主 agent 呼叫子 agent 當工具」**，不是真的多 agent orchestration

### Skills（動態載入）

寫了 13 個 skill（`packages/core/src/application/assistant/skills/`）：

| Skill | 幹嘛 |
|---|---|
| `tracks` | 建／改／跑 Track Block（產品主打） |
| `draft-emails` | 從 context 寫郵件回覆 |
| `meeting-prep` | 整理與會者背景做會前 brief |
| `doc-collab` | 建／改筆記 |
| `create-presentations` | 產 PDF 簡報 |
| `organize-files` | 找／搬本機檔案 |
| `background-agents` | 建立背景 agent workflow |
| `mcp-integration` | 探索並使用 MCP server 工具 |
| `composio-integration` | Gmail/Slack/Notion/Jira… |
| `app-navigation` | 跳轉、改視圖、建 base view |
| `browser-control` | 控制內嵌瀏覽器 |
| `deletion-guardrails` | 刪東西前的確認流程 |
| `builtin-tools` | 教它怎麼用 `executeCommand` |

每個 skill 是一段**預先寫好的 Markdown 指引字串**（～300 行起跳），**不是 load 就塞進 prompt**——而是 Copilot 自己在 system prompt 裡看到「skill catalog」後，**動態呼叫 `loadSkill` 工具**把它要的那份拉進 context。省 token、有針對性。

### Builtin tools（40+）

分類：

- **Workspace 檔案操作**：`workspace-readFile` / `writeFile` / `edit` / `readdir` / `glob` / `grep` / `mkdir` / `rename` / `copy` / `remove`（一律 trash 不真刪）
- **文件解析**：`parseFile`（PDF/Excel/Word/CSV）+ `LLMParse`（掃描件丟多模態 LLM）
- **MCP / Composio**：`addMcpServer` / `listMcpTools` / `executeMcpTool` / `composio-*`
- **Track**：`update-track-content` / `run-track-block`
- **Web/Search**：`web-search`（Exa）、`workspace-grep`
- **App 控制**：`app-navigation`（開筆記、切視圖、建 base 等）
- **記憶**：`save-to-memory`（寫到 `knowledge/Agent Notes/inbox.md`）
- **危險**：`executeCommand`（有 allowlist，不認得的指令會 raise `tool-permission-request` event，UI 跳確認）
- **其他**：`browser-control`、`analyzeAgent`、`loadSkill`

### Run 的持久化

每次 agent run 寫成 `~/.rowboat/runs/<runId>.jsonl`，一行一個 event（LLM text delta、tool call、tool result、permission request…）。這是**完整 audit trail**：
- 介面上的歷史對話其實是在 replay 這些 event
- 主行程重開也不會丟
- 可以寫 script 自己分析（reasoning trace、cost、tool 使用統計）

### LLM Provider 抽象（BYOM）

`packages/core/src/models/models.ts` 一個 switch 搞定：

```ts
switch (config.flavor) {
  case "openai": ...
  case "anthropic": ...
  case "google": ...
  case "ollama": ...             // ← 完全離線可用
  case "openai-compatible": ...  // ← LM Studio, LocalAI
  case "openrouter": ...
  case "aigateway": ...           // ← 他們自家 SaaS
}
```

設定檔 `~/.rowboat/config/models.json`。還有 `knowledgeGraphModel` 可以指定「背景整理筆記用便宜模型」——主聊天用 Sonnet/GPT-5、背景整理用 Haiku/gpt-5-mini，**省很多錢**。

---

## UI 亮點

### 三欄佈局

```
┌──────────┬──────────────────────────┬──────────────┐
│ 檔案樹     │   Tiptap 編輯器（多分頁）│ Copilot 聊天  │
│ (可收合)   │                          │ (可最大化)    │
│          │    多行筆記、Track 卡片    │ 工具呼叫卡片   │
└──────────┴──────────────────────────┴──────────────┘
                    ↑  Cmd+K 開搜尋/提問 palette
```

### Tiptap 編輯器 + 大量客製 node

除了 Track Block，還有：

- `TaskBlockExtension`、`PromptBlockExtension`（也是 YAML fence 觸發自動化）
- `WikiLinkExtension`：打 `[[Note]]` 自動轉成 clickable 連結
- `ImageBlock` / `EmbedBlock` / `IframeBlock`
- `ChartBlock` / `TableBlock` / `CalendarBlock`
- `EmailBlock` / `TranscriptBlock`
- `MermaidBlock`

**Markdown ↔ Tiptap 雙向轉換**在 `markdown-editor.tsx` 處理，包含用零寬度空白保留空行等小細節。**Autosave 500ms debounce**，並過濾自己寫回的 file watcher 事件避免 undo 紀錄爆掉。

### Cmd+K Palette

兩種模式（Tab 切換）：
- **Chat mode**：直接問 Copilot，會帶當前檔案 + 行號當 context chip
- **Search mode**：模糊搜尋 knowledge 檔 + 歷史對話

### Copilot 側邊聊天

- `@mention` 檔案：fuzzy search，按方向鍵選、Enter 送，把 mention 當 metadata 傳
- **Tool call 可視化**：每個 tool call 一張可展開卡片，顯示 input/output JSON、狀態 badge（pending→running→done）
- **串流渲染**：`useSmoothedText` hook 讓 token 平滑出現
- **權限流程**：`executeCommand` 遇未知指令時，主行程 bus 發 `tool-permission-request`，UI 跳 dialog，使用者同意就自動加進 allowlist 下次不問

### 語音（雙向）

- **輸入**：Deepgram WebSocket 串流 STT，interim text 即時顯示
- **輸出**：ElevenLabs TTS，**邊播邊抓下一段**（chunk pre-fetch）把延遲藏掉
- 跟 `useMeetingTranscription` hook 一起可接 Zoom/Meet 的 screen audio

### PDF / 簡報匯出

工具列有 `export:note` dropdown：Markdown / PDF / DOCX。**簡報（deck）是 `create-presentations` skill 的工作**——它呼叫工具產生 HTML/reveal.js 再轉 PDF，用 knowledge graph 抓 context 填內容。

---

## 幾個值得注意的設計決策

**值得抄**：

1. **Single-writer invariant**：Renderer 絕對不自己寫檔，全走 IPC。避免 Tiptap autosave 跟 scheduler 搶寫。
2. **Event-sourced runs**：JSONL 一行一事件，UI 只是 replay，複雜度瞬間降低。
3. **Skill 動態載入**：catalog 放在 system prompt，內容按需 `loadSkill` 拉。省 token 又好加新技能。
4. **兩段式 routing**：Pass 1 寬鬆用便宜模型粗篩、Pass 2 嚴格用好模型精判。適合任何「要從一堆候選裡選」的場景。
5. **`knowledgeGraphModel` 分層**：主對話用貴模型、背景整理用便宜模型。這招所有產品都該學。
6. **把自動化寫在 Markdown 裡**：Track Block 這個設計讓「AI 背景任務」變成**筆記的一部分**，你可以 git commit、搜尋、分享。
7. **DI 容器**：awilix 讓測試、替換元件、mock 都好做。
8. **esbuild single-file bundle**：解 pnpm symlink + Electron Forge 打包的經典地雷。

**值得注意的取捨**：

1. **沒用向量庫**：全靠 ripgrep + LLM 自己找。優點：簡單、透明；缺點：筆記庫非常大時找得慢，且依賴 LLM 的名稱匹配能力。
2. **Backend 是效能瓶頸**：sync worker 多、scheduler 頻繁叫 LLM，長期累積下來 API 成本不小。
3. **Electron Forge + esbuild + pnpm workspace**：打包鏈複雜，新人入手門檻不低。
4. **事件歸檔沒 retention**：`events/done/` 會一直累積，沒看到自動清理邏輯。
5. **LLM 會看到所有郵件全文**：隱私邊界在 LLM API 本身，雖然可換 Ollama 但多數人還是用雲端 model。

---

## 跟 Open-Claude-Cowork 的對照

| 面向 | Open-Claude-Cowork | Rowboat (apps/x) |
|---|---|---|
| 定位 | Claude Code GUI 包裝 | 本地知識圖譜 AI 同事 |
| 產品完整度 | MVP (v0.0.2) | 完整產品（Y Combinator 公司） |
| 核心資料模型 | Session + Message（SQLite） | Markdown Vault + Events + Runs |
| agent 來源 | `@anthropic-ai/claude-agent-sdk` | 自寫 AgentRuntime + Vercel AI SDK |
| LLM 綁定 | Claude 限定 | 11+ 家 provider 都支援 |
| 整合能力 | 無 | Gmail / Calendar / Fireflies / Granola / MCP / Composio / Exa / Deepgram / ElevenLabs |
| 自動化 | 無 | Track Blocks（cron / event / 組合） |
| UI 複雜度 | 聊天介面 | 編輯器 + 聊天 + 檔案樹 + Cmd+K + 語音 |
| 程式碼規模 | ~25 檔、千行級 | 900+ 檔、數萬行 |
| 適合作為你的 reference | 學「怎麼把 agent SDK 包成 GUI」 | 學「怎麼設計一個**完整的 AI 產品**」 |

**重點**：兩份都很有價值，但方向完全不同。Open-Claude-Cowork 是**技術樣板**，Rowboat 是**產品樣板**。

---

## 延伸閱讀地圖

如果要深入研究某塊，直接讀：

| 主題 | 起點檔案 |
|---|---|
| **Track Blocks 全貌** | `apps/x/TRACKS.md`（26KB 的完整文件） |
| **Agent loop** | `apps/x/packages/core/src/agents/runtime.ts` |
| **Builtin tools 列表** | `apps/x/packages/core/src/application/lib/builtin-tools.ts` |
| **Copilot 系統 prompt** | `apps/x/packages/core/src/application/assistant/instructions.ts` |
| **Skills 寫法範例** | `apps/x/packages/core/src/application/assistant/skills/tracks/skill.ts` |
| **Knowledge index 邏輯** | `apps/x/packages/core/src/knowledge/knowledge_index.ts` |
| **Gmail sync** | `apps/x/packages/core/src/knowledge/sync_gmail.ts` |
| **LLM Provider 抽象** | `apps/x/packages/core/src/models/models.ts` |
| **Track scheduler** | `apps/x/packages/core/src/knowledge/track/scheduler.ts` |
| **Tiptap 擴充** | `apps/x/apps/renderer/src/extensions/` |
| **IPC schema** | `apps/x/packages/shared/src/ipc.ts` |
| **整體 React 佈局** | `apps/x/apps/renderer/src/App.tsx`（大檔） |

---

## 等你給場景

這份專案的**可擴充面非常廣**——Markdown vault、Track Blocks、Copilot skills、MCP tools 任一個都可以延伸出獨立產品。你下一步給我你想解的具體場景（**誰會用、要解什麼痛點、目前他怎麼做**），我才能判斷：

1. 要不要 fork Rowboat 改，還是從零寫
2. 要借用哪些子系統（Track Blocks、Markdown vault、skill pattern…）
3. 你的差異化空間在哪
4. 開發成本與時間表

跟前一份 Open-Claude-Cowork 分析不同，**Rowboat 已經佔了「通用 personal AI coworker」這個位置**——你要做類似的東西必須要有明確切角，否則會正面對撞已有 YC S24 加持、產品完整度極高的對手。
