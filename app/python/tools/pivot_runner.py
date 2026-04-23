"""
run_pivot tool
---------------
pandas.pivot_table 的薄包裝。結果寫到同一個 pivots_<timestamp>.xlsx（多個 pivot
會成為不同分頁），方便後續給 render_chart 讀取。
"""
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


VALID_AGG = {"sum", "count", "mean", "median", "min", "max", "nunique"}


def _safe(v: Any) -> Any:
    if pd.isna(v):
        return None
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    if isinstance(v, (int, float, str, bool)):
        return v
    return str(v)


def run_pivot(
    master_path: str,
    master_sheet: str,
    index: list,
    values: str,
    aggfunc: str = "sum",
    columns: list | None = None,
    output_dir: str = ".",
    output_name: str | None = None,
    pivot_name: str = "pivot",
) -> dict:
    """
    Args:
        master_path: 總表檔
        master_sheet: 總表分頁名
        index:  [col, ...]  樞紐的列維度
        values: str         要彙總的數值欄（單一欄）
        aggfunc: "sum" | "count" | "mean" | "median" | "min" | "max" | "nunique"
        columns: [col, ...] 可選的行維度
        output_dir: 輸出資料夾
        output_name: 預設 `pivots_YYYYMMDD_HHMMSS.xlsx`；若已存在會 append 新分頁
        pivot_name: 這份樞紐在輸出檔裡的分頁名

    Returns:
        {
            "output_path": str,
            "sheet_name": str,
            "shape": [rows, cols],
            "preview": [[...], ...],   # 前 10×10
            "index_values": [...],
            "column_values": [...] | None,
        }
    """
    if aggfunc not in VALID_AGG:
        raise ValueError(f"非法 aggfunc='{aggfunc}'（必須 {VALID_AGG}）")
    if not index:
        raise ValueError("index 至少一個欄位")
    if not values:
        raise ValueError("values 不能空")

    mp = Path(master_path)
    if not mp.exists():
        raise FileNotFoundError(f"總表檔不存在：{mp}")

    df = pd.read_excel(mp, sheet_name=master_sheet)
    for col in index + (columns or []) + [values]:
        if col not in df.columns:
            raise KeyError(f"欄位 '{col}' 不存在。可用：{list(df.columns)}")

    pivot = df.pivot_table(
        index=index,
        columns=columns if columns else None,
        values=values,
        aggfunc=aggfunc,
        fill_value=0,
    )

    # --- 輸出（append 模式） ---
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if output_name is None:
        output_name = f"pivots_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    out_path = out_dir / output_name

    # 若檔案已存在 → 用 append mode；否則建新檔
    sheet_clean = str(pivot_name)[:31]  # Excel sheet name 最多 31 字
    if out_path.exists():
        try:
            with pd.ExcelWriter(out_path, engine="openpyxl", mode="a", if_sheet_exists="replace") as xw:
                pivot.to_excel(xw, sheet_name=sheet_clean)
        except Exception:
            # 若 append 失敗（損壞或舊 openpyxl 版本），退回重建
            with pd.ExcelWriter(out_path, engine="openpyxl") as xw:
                pivot.to_excel(xw, sheet_name=sheet_clean)
    else:
        with pd.ExcelWriter(out_path, engine="openpyxl") as xw:
            pivot.to_excel(xw, sheet_name=sheet_clean)

    # --- preview (最多 10×10) ---
    small = pivot.iloc[:10, :10]
    preview_rows = small.reset_index().values.tolist()
    preview_rows = [[_safe(v) for v in r] for r in preview_rows]

    return {
        "output_path": str(out_path),
        "sheet_name": sheet_clean,
        "shape": [int(pivot.shape[0]), int(pivot.shape[1])],
        "preview": preview_rows,
        "index_values": [_safe(v) for v in list(pivot.index)[:20]],
        "column_values": [_safe(v) for v in list(pivot.columns)[:20]] if columns else None,
    }
