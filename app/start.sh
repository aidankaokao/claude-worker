#!/usr/bin/env bash
# ============================================================
# Claude Worker — 啟動腳本
# 用法：在 app/ 目錄下執行 ./start.sh
# 首次執行會自動裝依賴；之後每次啟動會自動 build main + 開 GUI
# ============================================================
set -e

# cd 到腳本所在目錄（app/）
cd "$(dirname "$0")"

BLUE='\033[0;34m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
NC='\033[0m' # reset

echo -e "${BLUE}→ Claude Worker 啟動中...${NC}"

# ---- 1. 檢查 Node 版本 ----
if ! command -v node >/dev/null 2>&1; then
    echo -e "${RED}✗ 找不到 node。請先安裝 Node.js 22+${NC}"
    exit 1
fi
NODE_MAJOR=$(node -v | sed 's/v//' | cut -d. -f1)
if [ "$NODE_MAJOR" -lt 20 ]; then
    echo -e "${RED}✗ Node 版本過舊（目前 $(node -v)），需要 20+${NC}"
    exit 1
fi
echo -e "${GREEN}✓ Node $(node -v)${NC}"

# ---- 2. 檢查 Ollama（軟性，沒裝也能開 GUI）----
if command -v ollama >/dev/null 2>&1; then
    if pgrep -x ollama >/dev/null 2>&1 || curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
        echo -e "${GREEN}✓ Ollama 執行中${NC}"
    else
        echo -e "${YELLOW}⚠ 偵測到 Ollama 已安裝但未啟動${NC}"
        echo -e "${YELLOW}  要用 LLM 功能請另開 terminal 執行：ollama serve${NC}"
    fi
else
    echo -e "${YELLOW}⚠ 未安裝 Ollama（GUI 仍可開啟，但無法使用 LLM）${NC}"
fi

# ---- 3. 安裝 npm 依賴（首次）----
if [ ! -d "node_modules" ]; then
    echo -e "${BLUE}→ 首次執行，安裝 npm 依賴（需要 1–2 分鐘）...${NC}"
    npm install
fi

# ---- 3b. 建立 Python venv（首次）----
if [ ! -d "python/.venv" ]; then
    if ! command -v python3 >/dev/null 2>&1; then
        echo -e "${RED}✗ 找不到 python3。Python 工具會無法使用。${NC}"
        echo -e "${RED}  請先安裝 Python 3.11+：brew install python@3.12${NC}"
    else
        echo -e "${BLUE}→ 首次執行，建立 Python venv（1–2 分鐘）...${NC}"
        python3 -m venv python/.venv
        python/.venv/bin/pip install --quiet --upgrade pip
        python/.venv/bin/pip install --quiet -r python/requirements.txt
        echo -e "${GREEN}✓ Python venv 建立完成：python/.venv/${NC}"
    fi
fi

# ---- 4. 清掉上次殘留的本 app 的 process ----
# 只殺「跑在 app 目錄下」的 vite／electron，避免影響你其他正在跑的 dev server
APP_DIR="$(pwd)"
# 殺掉本 app 的 vite（用完整路徑匹配，避免誤殺其他 5173 上的 app）
pkill -f "node.*${APP_DIR}/node_modules/.bin/vite" 2>/dev/null || true
pkill -f "${APP_DIR}/node_modules/electron" 2>/dev/null || true
sleep 1

# 若 port 9173（本 app 專用）仍被佔用才殺
if lsof -ti:9173 >/dev/null 2>&1; then
    echo -e "${YELLOW}⚠ Port 9173 被佔用，清理中...${NC}"
    lsof -ti:9173 | xargs kill -9 2>/dev/null || true
    sleep 1
fi

# ---- 5. 啟動 ----
echo -e "${BLUE}→ 啟動 Vite dev server + Electron...${NC}"
echo -e "${YELLOW}  Ctrl+C 可停止所有服務${NC}"
echo ""

# npm run dev 內部會：
#   1) 用 esbuild 打包 main + preload 到 dist-electron/
#   2) 平行啟動 vite (port 5173) 與 electron
exec npm run dev
