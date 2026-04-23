"""
render_chart tool
------------------
從某個樞紐分頁（或任何二維 DataFrame）產出 PNG chart。
支援：bar / stacked_bar / line / pie。

中文字型設定集中在 module load 時處理，避免每次呼叫都重設。
"""
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as _fm
import matplotlib.pyplot as plt
import pandas as pd


# 設定中文字型（挑第一個 matplotlib 找得到的）
_available = {f.name for f in _fm.fontManager.ttflist}
for _cand in ["Heiti TC", "Hiragino Sans GB", "Apple LiGothic", "AppleGothic", "Arial Unicode MS"]:
    if _cand in _available:
        matplotlib.rcParams["font.family"] = [_cand]
        break
matplotlib.rcParams["axes.unicode_minus"] = False


VALID_CHART_TYPES = {"bar", "stacked_bar", "line", "pie"}


def render_chart(
    data_path: str,
    sheet_name: str,
    chart_type: str,
    title: str,
    output_dir: str,
    output_name: str | None = None,
    ylabel: str = "",
    xlabel: str = "",
) -> dict:
    """
    Args:
        data_path: 要畫圖的資料檔（通常是 run_pivot 產出的 pivots_*.xlsx）
        sheet_name: 分頁名
        chart_type: "bar" / "stacked_bar" / "line" / "pie"
        title: 圖表標題
        output_dir: PNG 輸出資料夾
        output_name: 預設 `chart_<sheet>_<timestamp>.png`
        ylabel, xlabel: 可選軸標籤

    Returns:
        {
            "output_path": str,
            "chart_type": str,
            "size_kb": float,
            "shape": [rows, cols],
        }
    """
    if chart_type not in VALID_CHART_TYPES:
        raise ValueError(f"非法 chart_type='{chart_type}'（必須 {VALID_CHART_TYPES}）")

    dp = Path(data_path)
    if not dp.exists():
        raise FileNotFoundError(f"資料檔不存在：{dp}")

    # pivot 分頁的第一欄通常是 index，用 index_col=0 吃進來
    df = pd.read_excel(dp, sheet_name=sheet_name, index_col=0)
    if df.empty:
        raise ValueError(f"分頁 '{sheet_name}' 沒有資料")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if output_name is None:
        safe_sheet = "".join(c if c.isalnum() or c in "-_" else "_" for c in sheet_name)[:40]
        output_name = f"chart_{safe_sheet}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    out_path = out_dir / output_name

    # --- 繪圖 ---
    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=150)

    if chart_type == "bar":
        df.plot(kind="bar", ax=ax, edgecolor="white", width=0.7)
    elif chart_type == "stacked_bar":
        df.plot(kind="bar", stacked=True, ax=ax, edgecolor="white", width=0.7)
    elif chart_type == "line":
        df.plot(kind="line", ax=ax, marker="o", linewidth=2)
    elif chart_type == "pie":
        # pie chart 只吃單一 series → 取第一欄
        series = df.iloc[:, 0] if df.shape[1] > 1 else df.iloc[:, 0]
        colors = ["#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#70AD47", "#5B9BD5", "#FF6F61"]
        ax.pie(
            series,
            labels=series.index,
            autopct="%1.1f%%",
            startangle=90,
            colors=colors[: len(series)],
            wedgeprops={"edgecolor": "white", "linewidth": 2},
        )
        ax.axis("equal")

    ax.set_title(title, fontsize=14, pad=14)
    if chart_type != "pie":
        ax.set_ylabel(ylabel or "")
        ax.set_xlabel(xlabel or "")
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        if df.shape[1] > 1:
            ax.legend(loc="upper right", frameon=False, fontsize=9)
        plt.xticks(rotation=0, fontsize=9)

    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return {
        "output_path": str(out_path),
        "chart_type": chart_type,
        "size_kb": round(out_path.stat().st_size / 1024, 1),
        "shape": [int(df.shape[0]), int(df.shape[1])],
    }
