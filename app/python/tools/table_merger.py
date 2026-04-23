"""
merge_tables tool
------------------
從一個 base 檔開始，依序 merge 多個 right 檔（pandas.merge），結果寫到
<output_dir>/master_<timestamp>.xlsx。

安全規則：永遠寫新檔，絕不覆寫輸入。
"""
from datetime import datetime
from pathlib import Path

import pandas as pd


VALID_HOW = {"left", "right", "inner", "outer"}


def merge_tables(
    base: dict,
    joins: list,
    output_dir: str,
    output_name: str | None = None,
) -> dict:
    """
    Args:
        base: {"path": str, "sheet": str}
        joins: [
            {
              "path": str, "sheet": str,
              "how": "left" | "right" | "inner" | "outer",
              "left_on": str,      # 指 base / 目前已合表上的欄位
              "right_on": str,     # 指這個 join 表的欄位
            },
            ...
        ]
        output_dir: 輸出資料夾（不存在會建）
        output_name: 不指定則自動 `master_YYYYMMDD_HHMMSS.xlsx`

    Returns:
        {
            "output_path": str,
            "base_rows": int,
            "final_rows": int,
            "final_columns": [str, ...],
            "join_summary": [
                {
                    "with_file": str, "with_sheet": str,
                    "how": str, "left_on": str, "right_on": str,
                    "rows_before": int, "rows_after": int,
                    "matched_rows": int,
                    "columns_added": [str, ...],
                },
                ...
            ],
        }
    """
    # --- 驗證 ---
    if not joins:
        raise ValueError("至少需要一個 join 設定")
    for j in joins:
        if j.get("how", "left") not in VALID_HOW:
            raise ValueError(f"非法 how='{j.get('how')}'（必須 {VALID_HOW}）")
        for k in ("path", "sheet", "left_on", "right_on"):
            if not j.get(k):
                raise ValueError(f"join 缺少必要欄位：{k}")

    # --- 讀 base ---
    bp = Path(base["path"])
    if not bp.exists():
        raise FileNotFoundError(f"base 檔不存在：{bp}")
    master = pd.read_excel(bp, sheet_name=base["sheet"])
    base_rows = len(master)

    join_summary = []

    for j in joins:
        rp = Path(j["path"])
        if not rp.exists():
            raise FileNotFoundError(f"join 檔不存在：{rp}")

        right = pd.read_excel(rp, sheet_name=j["sheet"])
        how = j.get("how", "left")
        left_on = j["left_on"]
        right_on = j["right_on"]

        if left_on not in master.columns:
            raise KeyError(f"目前總表無欄位 '{left_on}'。可用：{list(master.columns)}")
        if right_on not in right.columns:
            raise KeyError(f"{rp.name} 無欄位 '{right_on}'。可用：{list(right.columns)}")

        cols_before = set(master.columns)
        rows_before = len(master)

        # 若 left_on 和 right_on 同名 pandas 會自動處理；不同名的話 pandas 會保留兩個
        # 欄位——我們用 suffixes 避免衝突，結束後把 right_on（重複鍵）丟掉
        merged = master.merge(
            right,
            how=how,
            left_on=left_on,
            right_on=right_on,
            suffixes=("", f"_from_{rp.stem}"),
        )

        # 若左右 key 不同名，刪掉 right_on（因為資訊已在 left_on）
        if left_on != right_on and right_on in merged.columns:
            merged = merged.drop(columns=[right_on])

        matched = int(merged[left_on].notna().sum())  # left 有值而對應 right 有 match 的列
        cols_after = set(merged.columns)

        join_summary.append({
            "with_file": rp.name,
            "with_sheet": j["sheet"],
            "how": how,
            "left_on": left_on,
            "right_on": right_on,
            "rows_before": int(rows_before),
            "rows_after": int(len(merged)),
            "matched_rows": matched,
            "columns_added": sorted(cols_after - cols_before),
        })

        master = merged

    # --- 寫出 ---
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if output_name is None:
        output_name = f"master_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    out_path = out_dir / output_name

    with pd.ExcelWriter(out_path, engine="openpyxl") as xw:
        master.to_excel(xw, sheet_name="總表", index=False)

    return {
        "output_path": str(out_path),
        "base_rows": int(base_rows),
        "final_rows": int(len(master)),
        "final_columns": [str(c) for c in master.columns.tolist()],
        "join_summary": join_summary,
    }
