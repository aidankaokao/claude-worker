"""
inspect_excel tool
-------------------
檢視一份 Excel 檔：列出所有分頁、每個分頁的欄位、總列數、以及前 N 列預覽。
這是 agent 看到檔案後第一步做的事——沒預覽就無法決定後續 join / pivot 邏輯。
"""
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import load_workbook


def _safe_preview_value(v: Any) -> Any:
    """把 cell 內容轉成 JSON-friendly 型別。"""
    if pd.isna(v):
        return None
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    # int / float / str / bool 直接回傳
    if isinstance(v, (int, float, str, bool)):
        return v
    # 其他（datetime.date 等）轉字串
    return str(v)


def inspect_excel(path: str, preview_rows: int = 10) -> dict:
    """
    Args:
        path: Excel 檔絕對路徑（.xlsx / .xlsm）
        preview_rows: 每個分頁要預覽的列數（預設 10）

    Returns:
        {
            "file": str,
            "file_size_kb": float,
            "sheets": [
                {
                    "name": str,
                    "columns": [str, ...],
                    "total_rows": int,       # 不含 header
                    "preview": [[...], ...], # 前 N 列，JSON-friendly
                    "has_merged_cells": bool,
                    "has_formulas": bool,
                },
                ...
            ]
        }
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"檔案不存在：{path}")
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ValueError(f"不是 Excel 檔（副檔名應為 .xlsx 或 .xlsm）：{path}")

    # 用 data_only=True 讀取計算後的值，避免公式字串干擾
    wb = load_workbook(path, data_only=True, read_only=False)
    # 另外開一份非 data_only 的來偵測公式
    wb_formulas = load_workbook(path, data_only=False, read_only=False)

    sheets: list[dict] = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        ws_f = wb_formulas[sheet_name]

        # 用 pandas 讀預覽（穩）
        df = pd.read_excel(path, sheet_name=sheet_name, nrows=preview_rows)

        # 總列數（扣 header 一列；若整份都空才回 0）
        total_rows = max(0, (ws.max_row or 1) - 1)

        # 預覽資料 → JSON-friendly
        preview = [
            [_safe_preview_value(v) for v in row]
            for row in df.itertuples(index=False, name=None)
        ]

        # 合併儲存格
        has_merged = len(ws.merged_cells.ranges) > 0

        # 公式偵測：掃前 50 列、任一 cell 的 value 是以 = 開頭字串 → 有公式
        has_formulas = False
        for row in ws_f.iter_rows(min_row=1, max_row=min(50, ws_f.max_row or 1)):
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    has_formulas = True
                    break
            if has_formulas:
                break

        sheets.append({
            "name": sheet_name,
            "columns": [str(c) for c in df.columns.tolist()],
            "total_rows": total_rows,
            "preview": preview,
            "has_merged_cells": has_merged,
            "has_formulas": has_formulas,
        })

    wb.close()
    wb_formulas.close()

    return {
        "file": str(p),
        "file_size_kb": round(p.stat().st_size / 1024, 1),
        "sheets": sheets,
    }
