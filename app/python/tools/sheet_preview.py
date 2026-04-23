"""
preview_sheet tool
-------------------
比 inspect_excel 更深：讀指定分頁的前 N 列，附 dtype 資訊。
agent 決定要 merge / pivot 前用它看具體資料樣子。
"""
from pathlib import Path
from typing import Any

import pandas as pd


def _safe(v: Any) -> Any:
    """轉 JSON-friendly。"""
    if pd.isna(v):
        return None
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    if isinstance(v, (int, float, str, bool)):
        return v
    return str(v)


def preview_sheet(path: str, sheet_name: str, rows: int = 20) -> dict:
    """
    Args:
        path: Excel 檔絕對路徑
        sheet_name: 分頁名
        rows: 前 N 列（預設 20，上限 100）

    Returns:
        {
            "file": str, "sheet": str,
            "columns": [str, ...],
            "dtypes": {col: dtype_str},
            "total_rows": int,
            "preview": [[...], ...]
        }
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"檔案不存在：{path}")
    rows = max(1, min(rows, 100))

    # 先讀 schema 不限列數（只讀 header + 算總列數）
    df_full = pd.read_excel(path, sheet_name=sheet_name)
    df = df_full.head(rows)

    dtypes = {str(c): str(df_full[c].dtype) for c in df_full.columns}
    preview = [[_safe(v) for v in row] for row in df.itertuples(index=False, name=None)]

    return {
        "file": str(p),
        "sheet": sheet_name,
        "columns": [str(c) for c in df_full.columns.tolist()],
        "dtypes": dtypes,
        "total_rows": int(len(df_full)),
        "preview": preview,
    }
