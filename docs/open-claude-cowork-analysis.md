# Open-Claude-Cowork 參考專案分析

> 目的：用白話講清楚這份參考專案在做什麼，並評估自己開類似專案的可行性。
> 原始碼位置：`reference/Open-Claude-Cowork/`

---

## 一句話總結

**Open-Claude-Cowork 就是「Claude Code 的 GUI 殼」**——把原本只能在 terminal 跑的 Claude Code，包成一個 Electron 桌面 app，讓使用者用滑鼠點選建立任務、看著 agent 一步步執行、管理多個對話 session。它**沒有重寫 agent 引擎**，底層仍然是 Anthropic 官方的 `@anthropic-ai/claude-agent-sdk`。

簡單講：**UI 層做工，引擎直接用官方的**。

---

## 它想解決什麼問題

Claude Code 本身很強，但有三個日常痛點：

| 痛點 | Open-Claude-Cowork 的解法 |
|---|---|
| 只能在 terminal 跑，看工具輸出很痛苦 | 用視覺化卡片呈現每個 tool use / 結果 / thinking |
| 多個 session 同時在跑很難追 | 左側 sidebar 列出所有 session，點了就切過去 |
| 新手不會寫 Agent SDK | 建任務只要填「要做什麼」＋「在哪個資料夾」 |

加上一個貼心設計：**直接讀 `~/.claude/settings.json`**，已經裝過 Claude Code 的人不用重新設 API key。

---

## 技術棧

| 層 | 技術 |
|---|---|
| 桌面殼 | Electron 39 |
| 前端 | React 19 + Zustand + Tailwind 4 + Radix UI + react-markdown |
| 主行程 | TypeScript + Node + `better-sqlite3` |
| Agent 引擎 | `@anthropic-ai/claude-agent-sdk@0.2.6`（**有 patch**，見下文） |
| 建置 | Vite + electron-builder + Bun |

整體算是 2025 年下半年的標配前端棧，沒有奇怪選擇。

---

## 架構圖（文字版）

```
┌─────────────── Renderer（React）──────────────┐
│  Sidebar  │   訊息流 + DecisionPanel           │
│  ─────────┼──────────────────────────────      │
│           Zustand 單一 store                   │
└────────────────── window.electron ────────────┘
                       ↕ IPC
┌──────────────── Main Process（Node）──────────┐
│  ipc-handlers.ts ─→ runner.ts（呼叫 query()） │
│         ↓                    │                 │
│  session-store.ts  ←→  SQLite（sessions.db）  │
│         ↓                    ↓                 │
│  claude-settings.ts ← ~/.claude/settings.json │
└─────────────────── 子行程 ─────────────────────┘
              fork() → claude-agent-sdk CLI
```

兩側用標準 Electron IPC 溝通；主行程**不自己跑 agent loop**，而是啟一個子行程跑 Claude Code CLI，再把子行程事件轉送回 UI。

---

## 一次任務的完整流程（白話走一遍）

假設使用者想叫 Claude 幫忙整理某個資料夾：

1. **點 `+ New Task`**：跳 `StartSessionModal`，填 prompt（「幫我整理這個資料夾」）+ 工作目錄（可以用 native file picker 選）。
2. **UI → 主行程**：送一條 IPC `client-event`，type `session.start`，payload 帶著 title、prompt、cwd、allowedTools。
3. **主行程建 session**：`ipc-handlers.ts` 呼叫 `sessions.createSession()` 寫一筆到 SQLite，在 memory 也留一份 `Session` 物件（含 `pendingPermissions` Map 和 `abortController`）。
4. **回送 `session.status=running`** 給 UI，讓 sidebar 顯示藍點。
5. **啟動 agent**：`runner.ts` 呼叫 SDK 的 `query()` 函式，傳入 prompt、cwd、環境變數（`ANTHROPIC_AUTH_TOKEN` 等）、`permissionMode: "bypassPermissions"`、以及一個 `canUseTool` callback。
6. **子行程 fork 啟動**（這裡有坑，下面會講）。
7. **事件串流**：`for await (const message of q)` 逐條收到 SDK 事件，包成 `stream.message` 廣播回 renderer。
8. **UI 即時渲染**：Zustand store 收到事件 → 塞進 `sessions[sessionId].messages` → React 重繪對應的 `EventCard`。
9. **如果 agent 要問問題**：呼叫到 `AskUserQuestion` 工具時，`canUseTool` 會觸發 `permission.request` 給 UI，`DecisionPanel` 顯示按鈕讓人選答案，回傳 `{ behavior: "allow", updatedInput: { answers } }`。
10. **其他工具全自動放行**（Read / Edit / Bash 通通不問）。
11. **結束**：收到 result message 就發 `session.status=completed`，同時把 SDK 自己的 `session_id` 存進 DB，之後續聊就靠這個 ID。

整個過程 UI 完全是被動的，所有邏輯都在主行程。

---

## 幾個值得抄或避開的設計

### 值得抄

**1. SQLite schema 極簡**
只有兩張表：
- `sessions`：id, title, claude_session_id, status, cwd, allowed_tools, last_prompt, timestamps
- `messages`：id, session_id (FK), data (**整個事件 JSON blob**), created_at

不做正規化，事件長怎樣就存怎樣，讀的時候再 parse。對這種「以時間序為主、不需要 query 欄位」的場景非常合適。

**2. Session 續聊交給 SDK**
從 init 訊息裡抓出 SDK 自己產生的 `session_id`，下次呼叫 `query()` 時帶 `resume: sessionId` 就好。**不用自己管 context window**，SDK 會自己處理。

**3. API 設定雙層 fallback**
先看自己的 `~/.electron/api-config.json`（app 自己的 userData），沒有就回去讀 `~/.claude/settings.json` 的 `env` 區塊，抓完就遷移到自己的設定檔。既保留獨立性，又享受零設定的體驗。

**4. 訊息視窗化**
`useMessageWindow` hook 只渲染最近 ~3 個 user turn 的訊息，往上捲才 lazy load 更舊的。長對話不會把 DOM 撐爆。

**5. Tool use 狀態追蹤**
用一個 module-level `toolStatusMap` 把 tool_use ID 跟它的結果對起來，卡片上會即時顯示 pending 轉圈 → 成功綠點 / 失敗紅點。體驗很像在看 IDE。

### 值得注意的坑

**1. 必須 patch SDK**
`patches/@anthropic-ai+claude-agent-sdk@0.2.6.patch` 把 SDK 內部的 `spawn()` 換成 `fork()`。**原因**：Claude Code CLI 是用 Node.js 的 IPC channel 跟 parent 通訊，`spawn` 沒有 IPC channel（只有 pipe），`fork` 才會建立 `stdio: "ipc"`。不 patch 的話主行程**收不到任何事件**，UI 會整個卡住。

這個 patch 也把 `windowsHide: true` 拿掉（fork 不支援），所以 Windows 上會有一個黑色 console 一閃而過，體驗不好。

**2. 權限預設全 bypass**
`runner.ts` 裡寫死 `permissionMode: "bypassPermissions"` + `allowDangerouslySkipPermissions: true`。只有 `AskUserQuestion` 會跳出決策面板，其他工具（Read/Edit/Bash）全自動放行。**這個 app 假設是本地信任環境**，不適合拿去當 SaaS 或共用機器。

**3. allowedTools 寫死**
UI 沒有自訂權限的地方，每個 session 都用 `"Read,Edit,Bash"`（見 `PromptInput.tsx`）。想加 MCP server 或限制某些工具要自己改程式。

**4. Title 生成會 call 一次完整 SDK**
幫 session 取名字的時候也是跑一次 `query()`，所以第一次建 session 會明顯慢。產品化的話應該改用便宜的 Haiku。

**5. Packaged app 的執行檔路徑要手動解析**
`claude-settings.ts` 裡有一大段 code 在處理「打包成 asar 之後，Claude Code 的 CLI 到哪裡找」的邏輯。開發階段用 `app.getAppPath()`，production 要指到 `app.asar.unpacked/...`。這是 Electron 常見的打包地雷。

---

## IPC 通道一覽

**renderer → main（單向）**
- `client-event`：一個大 channel，type 用來分：
  - `session.start` / `session.continue` / `session.stop` / `session.delete`
  - `session.list` / `session.history`
  - `permission.response`

**main → renderer（廣播）**
- `server-event`：payload 是 JSON 字串，type 分：
  - `stream.message`（最多的）、`stream.user_prompt`
  - `session.status` / `session.list` / `session.history` / `session.deleted`
  - `permission.request` / `runner.error`
- `statistics`：每 500ms 發 CPU / RAM / storage 資訊

**Invoke RPC（request-response）**
- `generate-session-title`（用 SDK 產 title）
- `get-recent-cwds` / `select-directory`（native file picker）
- `get-api-config` / `save-api-config` / `check-api-config`
- `getStaticData`（CPU model、總記憶體等）

整個 IPC 表大概就這些，**設計得比想像中乾淨**：幾乎所有事件都擠在 `client-event` / `server-event` 兩條管道，用 type 分流。

---

## UI 細節

- **佈局**：左側 280px sidebar（session 列表）＋右側主內容（title bar、訊息流、底部輸入框）。Radix Dialog 用來做 modal。
- **顏色語意**：running 藍 / completed 綠 / error 紅。sidebar 項目和訊息標頭都用同套色碼。
- **Zustand store 結構**：`sessions: Record<id, SessionView>`，每個 view 含 messages、permissionRequests、hydrated flag。另外有 activeSessionId、pendingStart、historyRequested(Set)、apiConfigChecked 等 UI-only 狀態。
- **EventCard 五種類型**：UserPrompt / SystemInit / Assistant（內含 thinking、text、tool_use）/ ToolResult（markdown 偵測 + 展開折疊）/ SessionResult（顯示 cost、tokens、時間）。
- **DecisionPanel**：`AskUserQuestion` 可以是單選／多選／含 Other 文字欄；單題單選自動送出，多題要按 Submit。
- **Sidebar 續聊小彩蛋**：右鍵選單有「複製 `claude --resume <id>`」，方便回到 CLI 繼續同一條 session。

---

# 可行性評估：我可以做類似的專案嗎？

## 結論先說

**可行，且 2026 年做這件事是合理時機。**

理由：
- Agent SDK 已公開且穩定，不用自己刻 agent loop
- Electron + React 模板成熟，90% 是 UX 設計工作
- 複用 `~/.claude/settings.json` 讓使用者上手摩擦趨近於零
- Open-Claude-Cowork 本身不大（src 約 25 個檔，幾千行 TS），閱讀門檻低

**最大風險**：Anthropic 官方已有 Claude desktop app，若未來把 Claude Code 功能整合進去，第三方 GUI 的差異化空間會被壓縮。做這題必須想清楚「我的版本為什麼存在」。

## 開發成本估算

以一人全職、前後端都熟、至少碰過 Electron 一次為前提：

| 里程碑 | 時間 |
|---|---|
| MVP（單 session、基本事件渲染、讀現有 settings） | 1 週 |
| 功能接近 Open-Claude-Cowork（多 session、續聊、SQLite、權限流、打包） | 3–4 週 |
| 加上差異化功能（看下面建議） | +2–4 週 |

如果是兼職，乘 2–3 倍。

## 技術難度分佈

| 項目 | 難度 | 備註 |
|---|---|---|
| Electron 主/渲染程序 IPC | 中 | 有現成 pattern，但 context isolation 的 preload 要小心 |
| Claude Agent SDK 串接 | 中 | 主要卡在 `fork` vs `spawn` 的 patch，不 patch 就收不到事件 |
| SQLite 儲存 | 低 | 兩張表就夠 |
| React 串流 UI | 中 | partial message、自動捲動、長對話虛擬化都要想 |
| 跨平台打包 | **高** | `better-sqlite3` 是 native module，要 rebuild；asar unpacked、code signing、notarization（Mac）通通是坑 |
| 權限系統 UI | 中 | `AskUserQuestion` 的 payload 格式很活，要小心 edge case |

## 建議的差異化方向（避開跟原專案正面打）

1. **多 agent 協作**：Open-Claude-Cowork 是單 agent 視圖。可以做 agent-to-agent、swarm、或 manager/worker 模式。
2. **細緻的權限 UI**：取代 bypass all，做白/黑名單、工具群組、審計日誌，讓它能放心地跑敏感任務。
3. **MCP server 管理面板**：目前沒有好用的 GUI 管 MCP server（設定、啟停、log）。
4. **任務模板**：「整理專案」「寫 README」「執行 migration」包成 preset，點一下就跑。
5. **整合本地知識來源**：把 Obsidian / Notion / Linear / Gmail 當 context 餵給 agent。
6. **非技術使用者介面**：Open-Claude-Cowork 仍然假設使用者懂「工作目錄」「session」「工具」等概念。可以做更親民的版本（例如用「專案」抽象取代 cwd）。
7. **觀測性**：好好地把每次 run 的 cost / token / 耗時存起來做 dashboard。

## 紅旗（要避開的陷阱）

- ❌ **不要自己重寫 Agent SDK**：追不上官方迭代，也沒必要。
- ❌ **不要在 bypass 模式下賣給陌生使用者**：安全責任太大，出事你擔。
- ❌ **不要一開始就跨平台**：先把 macOS 跑順，Windows/Linux 擺後面（尤其 Windows，`fork` + native module 很痛）。
- ❌ **不要綁死 Claude**：用 SDK 抽象層，保留未來換 model 的空間（雖然目前 Claude 是最強）。
- ❌ **不要忽略 IPC 序列化成本**：訊息流量大的時候，把整個 JSON 送來送去會卡 UI，考慮 binary encoding 或批次。

## 起步建議

如果你要開始，建議順序：

1. **先 fork 這個專案跑起來**，用 2–3 天確認它在你機器上 work，讀一輪程式碼
2. **抽出你覺得可以重用的部分**（IPC 結構、SQLite schema、runner 模式）
3. **決定 1 個差異化重點**（別貪心），圍繞它設計 UX
4. **從 MVP 開始**：單 session + 最基本的事件渲染，先跑通再加功能
5. **打包留到最後**：開發期間用 `bun run dev` 就好，native module 要 `electron-rebuild` 在 CI 自動跑

## 你已經有的優勢

- 目錄 `claude-worker/` 已經建好，`reference/` 也放了這份專案當參考
- 未來對話可以隨時叫 Claude 回來查某個實作細節，不用每次從頭讀
- 如果你用 Claude Code 開發這個 Claude GUI，是非常對稱的 dogfooding :)

---

## 進一步延伸閱讀（在這份參考專案裡）

若要深入某個主題，直接讀：

- **Agent 串接**：`src/electron/libs/runner.ts`（整個檔不到 200 行，是本專案最核心）
- **IPC 介面完整清單**：`src/electron/ipc-handlers.ts`
- **SDK patch 細節**：`patches/@anthropic-ai+claude-agent-sdk@0.2.6.patch`
- **事件渲染邏輯**：`src/ui/components/EventCard.tsx`（最大的 UI 檔，把所有事件類型都處理了）
- **狀態核心**：`src/ui/store/useAppStore.ts`（Zustand store，所有 server event 都在這裡轉換成 UI state）
- **Decision UX**：`src/ui/components/DecisionPanel.tsx`（權限流是 UX 最巧的地方）
