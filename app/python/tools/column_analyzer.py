"""
column_analyzer
----------------
兩個相關的工具：
  - analyze_column: 分析單一欄位的內容特徵（dtype/unique/null/top values）
  - find_join_overlap: 比對兩欄之間的重疊狀況，判斷是否真的可以 join

核心動機：agent 不能只看欄位名就決定 join key（A.設備ID vs B.設備編號 可能實際是
對應的）。這組工具讓它有「看資料」的依據。
"""
from pathlib import Path
from typing import Any

import pandas as pd


def _safe(v: Any) -> Any:
    if pd.isna(v):
        return None
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    if isinstance(v, (int, float, str, bool)):
        return v
    return str(v)


def analyze_column(
    path: str,
    sheet_name: str,
    column: str,
    top_n: int = 10,
) -> dict:
    """
    Args:
        path: Excel 絕對路徑
        sheet_name: 分頁名
        column: 要分析的欄位名
        top_n: 回傳最常見的前 N 個值（預設 10）

    Returns:
        {
            "column": str, "dtype": str,
            "total": int, "null_count": int,
            "unique_count": int, "is_unique": bool,
            "top_values": [[value, count], ...],
            "samples": [value × 5],
            "numeric_stats": {"min","max","mean","median"} | None,
            "key_candidacy": str,      # "strong" / "weak" / "not_key"
        }
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"檔案不存在：{path}")

    df = pd.read_excel(path, sheet_name=sheet_name)
    if column not in df.columns:
        raise KeyError(f"欄位 '{column}' 不存在。可用欄位：{list(df.columns)}")

    col = df[column]
    total = int(len(col))
    null_count = int(col.isna().sum())
    non_null = col.dropna()
    unique_count = int(non_null.nunique())
    is_unique = unique_count == len(non_null) and len(non_null) > 0

    # top values
    vc = non_null.value_counts().head(top_n)
    top_values = [[_safe(k), int(v)] for k, v in vc.items()]

    # samples
    samples = [_safe(v) for v in non_null.head(5).tolist()]

    # numeric stats
    numeric_stats = None
    if pd.api.types.is_numeric_dtype(col):
        numeric_stats = {
            "min": _safe(col.min()),
            "max": _safe(col.max()),
            "mean": round(float(col.mean()), 3) if not col.dropna().empty else None,
            "median": _safe(col.median()),
        }

    # key candidacy heuristic:
    #   strong  → is_unique 且 null_count == 0
    #   weak    → unique ratio > 0.9 且 null 比例 < 10%
    #   not_key → 其他
    if is_unique and null_count == 0:
        candidacy = "strong"
    elif (
        total > 0
        and unique_count / max(total, 1) > 0.9
        and null_count / max(total, 1) < 0.1
    ):
        candidacy = "weak"
    else:
        candidacy = "not_key"

    return {
        "column": column,
        "dtype": str(col.dtype),
        "total": total,
        "null_count": null_count,
        "unique_count": unique_count,
        "is_unique": is_unique,
        "top_values": top_values,
        "samples": samples,
        "numeric_stats": numeric_stats,
        "key_candidacy": candidacy,
    }


def find_join_overlap(
    left_path: str,
    left_sheet: str,
    left_col: str,
    right_path: str,
    right_sheet: str,
    right_col: str,
    sample_n: int = 5,
) -> dict:
    """
    比對兩欄的內容重疊，判斷是否實際可 join。

    Returns:
        {
            "left":  {"size": int, "unique": int, "null": int},
            "right": {"size": int, "unique": int, "null": int},
            "intersection": {
                "count": int,
                "pct_of_left_unique": float,   # 0-100
                "pct_of_right_unique": float,
            },
            "sample_matches":    [value × ≤ sample_n],
            "sample_left_only":  [value × ≤ sample_n],
            "sample_right_only": [value × ≤ sample_n],
            "recommendation": str,  # "high_overlap" / "medium_overlap" / "low_overlap"
        }
    """
    ldf = pd.read_excel(left_path, sheet_name=left_sheet)
    rdf = pd.read_excel(right_path, sheet_name=right_sheet)

    if left_col not in ldf.columns:
        raise KeyError(f"left 沒有欄位 '{left_col}'。可用：{list(ldf.columns)}")
    if right_col not in rdf.columns:
        raise KeyError(f"right 沒有欄位 '{right_col}'。可用：{list(rdf.columns)}")

    lcol = ldf[left_col]
    rcol = rdf[right_col]

    l_stats = {
        "size": int(len(lcol)),
        "unique": int(lcol.dropna().nunique()),
        "null": int(lcol.isna().sum()),
    }
    r_stats = {
        "size": int(len(rcol)),
        "unique": int(rcol.dropna().nunique()),
        "null": int(rcol.isna().sum()),
    }

    # 用字串化去比對，避免 int vs str 同值不匹配（例如 "001" vs 1）
    l_set = set(str(v) for v in lcol.dropna())
    r_set = set(str(v) for v in rcol.dropna())

    inter = l_set & r_set
    left_only = l_set - r_set
    right_only = r_set - l_set

    pct_left = round(100 * len(inter) / max(len(l_set), 1), 1)
    pct_right = round(100 * len(inter) / max(len(r_set), 1), 1)

    # 建議等級
    if pct_left >= 80 and pct_right >= 80:
        rec = "high_overlap"
    elif pct_left >= 40 or pct_right >= 40:
        rec = "medium_overlap"
    else:
        rec = "low_overlap"

    return {
        "left": l_stats,
        "right": r_stats,
        "intersection": {
            "count": len(inter),
            "pct_of_left_unique": pct_left,
            "pct_of_right_unique": pct_right,
        },
        "sample_matches": list(sorted(inter))[:sample_n],
        "sample_left_only": list(sorted(left_only))[:sample_n],
        "sample_right_only": list(sorted(right_only))[:sample_n],
        "recommendation": rec,
    }
