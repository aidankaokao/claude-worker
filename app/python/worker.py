#!/usr/bin/env python3
"""
JSON-RPC stdio worker.
Electron 主行程會把請求逐行寫進 stdin：{id, method, params}
Worker 執行對應的 tool 後逐行回寫 stdout：{id, result} 或 {id, error}

設計原則：
- 長駐一個 process，避免每次呼叫都 cold start
- stdout 只輸出 JSON-RPC 結果，其他日誌走 stderr
- 任何 exception 一律包進 error 回傳，不要讓 worker 崩潰
"""
import json
import sys
import traceback

from tools import (
    excel_inspector,
    workspace_scanner,
    sheet_preview,
    column_analyzer,
    table_merger,
    pivot_runner,
    chart_renderer,
)


TOOLS = {
    # 基本探索
    "inspect_excel": excel_inspector.inspect_excel,
    "list_project_excels": workspace_scanner.list_project_excels,
    "preview_sheet": sheet_preview.preview_sheet,
    # Key 判斷
    "analyze_column": column_analyzer.analyze_column,
    "find_join_overlap": column_analyzer.find_join_overlap,
    # Merge
    "merge_tables": table_merger.merge_tables,
    # Pivot + chart
    "run_pivot": pivot_runner.run_pivot,
    "render_chart": chart_renderer.render_chart,
    # Debug
    "ping": lambda: {"ok": True, "msg": "pong"},
}


def write_response(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def log(msg: str) -> None:
    sys.stderr.write(f"[worker] {msg}\n")
    sys.stderr.flush()


def main() -> None:
    log("ready")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            msg = json.loads(line)
        except json.JSONDecodeError as e:
            write_response({"id": None, "error": f"invalid JSON: {e}"})
            continue

        msg_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params", {}) or {}

        try:
            if method not in TOOLS:
                raise ValueError(f"unknown tool: {method}")
            result = TOOLS[method](**params)
            write_response({"id": msg_id, "result": result})
        except Exception as e:
            write_response({
                "id": msg_id,
                "error": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc(),
            })


if __name__ == "__main__":
    main()
