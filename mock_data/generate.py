"""
Mock data generator — 工廠生產異常紀錄分析場景
生成：3 份原始 Excel、1 份整理總表、PPT 模板 + 填好的範例、PNG 圖表

執行：cd mock_data && .venv/bin/python generate.py
"""

import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils.dataframe import dataframe_to_rows

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from pptx import Presentation
from pptx.util import Inches, Pt, Cm, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# --- 中文字型（從 matplotlib 已註冊的字型中挑一個）---
import matplotlib.font_manager as _fm
_available = {f.name for f in _fm.fontManager.ttflist}
for _cand in ["Heiti TC", "Hiragino Sans GB", "Apple LiGothic", "AppleGothic", "Arial Unicode MS"]:
    if _cand in _available:
        matplotlib.rcParams["font.family"] = [_cand]
        break
matplotlib.rcParams["axes.unicode_minus"] = False

random.seed(42)

OUT = Path(__file__).parent
CHARTS = OUT / "charts"
CHARTS.mkdir(exist_ok=True)

# 若 04 已存在 → 預設跳過資料重生（保留使用者對 04 的編輯）
# 要強制重生請加參數：.venv/bin/python generate.py --force
import sys as _sys
SKIP_DATA_REGEN = (OUT / "04_整理總表與分析.xlsx").exists() and "--force" not in _sys.argv


# ============================================================
# 1. 主檔：設備 & 產線
# ============================================================

EQUIPMENT_TYPES = ["射出機", "CNC加工機", "自動檢測機", "包裝機", "輸送設備"]
MANUFACTURERS = ["Fanuc", "Mitsubishi", "東台精機", "上銀科技", "Arburg"]
FACTORIES = ["廠區A", "廠區B"]
PRODUCT_LINES_INFO = [
    ("精密射出成型品", "廠區A"),
    ("汽車零組件", "廠區A"),
    ("家電塑件", "廠區A"),
    ("連接器組件", "廠區A"),
    ("感測模組", "廠區A"),
    ("醫療耗材", "廠區B"),
    ("消費電子外殼", "廠區B"),
    ("光學鏡頭", "廠區B"),
    ("半導體封裝盒", "廠區B"),
    ("精密齒輪", "廠區B"),
]
SUPERVISORS = [
    "陳建明", "林怡君", "王志遠", "張詩婷", "李俊傑",
    "黃美玲", "吳信宏", "劉雅慧", "蔡承翰", "鄭雪琳",
]

equipments = []
for i in range(1, 31):
    fac = FACTORIES[0] if i <= 15 else FACTORIES[1]
    eq_type = random.choice(EQUIPMENT_TYPES)
    equipments.append({
        "設備編號": f"EQ-{i:03d}",
        "設備名稱": f"{eq_type}#{i:02d}",
        "設備類型": eq_type,
        "製造商": random.choice(MANUFACTURERS),
        "購置日期": (datetime(2018, 1, 1) + timedelta(days=random.randint(0, 2500))).strftime("%Y-%m-%d"),
        "所在廠區": fac,
    })

product_lines = []
for i, (prod, fac) in enumerate(PRODUCT_LINES_INFO, start=1):
    product_lines.append({
        "產線編號": f"LINE-{i:02d}",
        "產線名稱": f"{prod}線",
        "主要產品": prod,
        "所屬廠區": fac,
        "產線負責人": SUPERVISORS[i - 1],
        "產能_件每小時": random.choice([80, 100, 120, 150, 200, 250, 300]),
    })


# ============================================================
# 2. 異常紀錄（200 筆，含文字描述 + 分類）
# ============================================================

# 分類 C 的 5 類，每類對應描述範本（A 欄）與備註範本（B 欄）
CATEGORY_TEMPLATES = {
    "設備故障": {
        "count": 50,
        "A_templates": [
            "{eq} 主軸出現異常震動，已緊急停機並通知維修組",
            "{eq} 馬達過熱保護啟動，冷卻風扇有異音",
            "{eq} 位置感測器訊號失效，需更換模組",
            "{eq} 油壓系統壓力不穩定，停機排查管路",
            "{eq} 皮帶斷裂導致傳動失效，影響生產",
            "{eq} 伺服控制器報錯代碼 E-4012，原因調查中",
            "{eq} 潤滑系統異常，自動補油裝置故障",
            "{eq} 液壓油位偏低，觸發低位警報停機",
        ],
        "B_templates": ["維修組已到場", "預計2小時內修復", "零件需調度待料", "外廠技師已聯繫", "", "已派工單"],
    },
    "物料問題": {
        "count": 35,
        "A_templates": [
            "原料 PE-{code} 規格不符，暫停投料並送檢",
            "關鍵射出料缺料，{line} 被迫停線等候補料",
            "供應商來料批號異常，品保介入檢驗中",
            "物料外包裝破損有污染疑慮，整批暫拒收",
            "投料色母比例錯誤，造成成品色差需重工",
            "上批殘料未清乾淨，混入新料影響品質",
        ],
        "B_templates": ["已通知採購", "待補料中", "改用替代料", "品保檢驗中", "客訴風險", ""],
    },
    "品質異常": {
        "count": 40,
        "A_templates": [
            "成品尺寸公差超標（+0.{n}mm），疑製程參數漂移",
            "表面外觀不良，發現連續刮傷紋路",
            "{eq} 產出品重量偏差，疑模具磨損需下機檢查",
            "連續 {n} 件尺寸 NG，啟動製程參數調整",
            "產品毛邊過大，疑鎖模力不足",
            "成品色差超出客戶規範範圍，整批待檢討",
            "{eq} 產品內部有氣泡瑕疵，推測射出壓力不足",
        ],
        "B_templates": ["需重工", "已隔離待檢討", "製程參數微調中", "通知品保", "客戶已知會", "全檢中"],
    },
    "人為疏失": {
        "count": 30,
        "A_templates": [
            "作業員操作失誤，誤按緊急停止鈕導致停線",
            "機台參數設定錯誤，導致該批次全數不良",
            "{eq} 未依 SOP 順序開機，觸發安全保護停機",
            "交接班紀錄遺漏，下一班重新試機測試",
            "作業員換模未按規範，造成首件不良",
            "模具溫度未預熱完成即開機，首批報廢",
        ],
        "B_templates": ["已安排教育訓練", "加強SOP宣導", "班長監督複訓", "建議調整工作分配", "已記錄績效", ""],
    },
    "公用系統": {
        "count": 45,
        "A_templates": [
            "廠區壓縮空氣壓力不足，影響 {eq} 氣動元件作動",
            "廠區瞬間停電 {n} 秒，多條產線受影響需重啟",
            "冷卻水塔出水溫度過高，{eq} 自動降載保護",
            "蒸氣供應不穩定，{line} 暫停生產等待回穩",
            "氮氣純度低於標準值，製程品質受影響",
            "廠務系統水壓波動，{eq} 冷卻異常",
            "空調系統故障，無塵室溫濕度失控",
        ],
        "B_templates": ["設備部維修中", "正聯繫廠務", "預計30分鐘內恢復", "已啟動備援系統", "", "待廠務回覆"],
    },
}

total = sum(v["count"] for v in CATEGORY_TEMPLATES.values())
assert total == 200, f"count mismatch: {total}"


def _render_desc(tmpl, eq_name, line_name):
    return (
        tmpl
        .replace("{eq}", eq_name)
        .replace("{line}", line_name)
        .replace("{code}", f"{random.randint(1000, 9999)}")
        .replace("{n}", str(random.randint(2, 20)))
    )


def _random_date():
    """Q1/2026 隨機日期（故意用三種格式讓 agent 處理時要正規化）"""
    start = datetime(2026, 1, 1)
    d = start + timedelta(days=random.randint(0, 89))
    fmt = random.choice(["%Y-%m-%d", "%m/%d/%Y", "%Y/%-m/%-d"])
    # macOS strftime 不支援 %-m，退回 %m
    try:
        return d.strftime(fmt)
    except Exception:
        return d.strftime(fmt.replace("%-m", "%m").replace("%-d", "%d"))


SHIFTS = ["早班", "中班", "晚班"]
OPERATORS = ["林志豪", "王麗華", "陳明遠", "楊雅芳", "何建國",
             "蘇怡靜", "許文彬", "葉佳玲", "周俊男", "鄭惠君",
             "賴美慧", "彭志強", "胡淑芬", "蔣家豪", "范雨薇"]

anomalies = []
record_id = 1
for cat, info in CATEGORY_TEMPLATES.items():
    for _ in range(info["count"]):
        eq = random.choice(equipments)
        line = random.choice(product_lines)
        # 盡量讓產線跟設備在同廠區
        if eq["所在廠區"] != line["所屬廠區"] and random.random() < 0.8:
            line = random.choice([l for l in product_lines if l["所屬廠區"] == eq["所在廠區"]])

        down_min = {
            "設備故障": random.randint(45, 240),
            "物料問題": random.randint(20, 120),
            "品質異常": random.randint(15, 90),
            "人為疏失": random.randint(5, 60),
            "公用系統": random.randint(10, 180),
        }[cat]
        loss_units = int(down_min / 60 * line["產能_件每小時"] * random.uniform(0.6, 1.0))

        anomalies.append({
            "紀錄編號": f"A{record_id:04d}",
            "日期": _random_date(),
            "班別": random.choice(SHIFTS),
            "產線編號": line["產線編號"],
            "設備編號": eq["設備編號"],
            "異常描述": _render_desc(random.choice(info["A_templates"]), eq["設備名稱"], line["產線名稱"]),
            "作業員備註": random.choice(info["B_templates"]),
            "停機時間_分鐘": down_min,
            "損失產能_件": loss_units,
            "回報人": random.choice(OPERATORS),
            "異常類型": cat,  # 欄位 C（整理總表會保留；原始檔拿掉）
        })
        record_id += 1

random.shuffle(anomalies)


# ============================================================
# 3. 寫 3 份原始 Excel
# ============================================================

def _write_plain(path, df, sheet_name="Sheet1"):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    for r in dataframe_to_rows(df, index=False, header=True):
        ws.append(r)
    # header 粗體
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
    # 欄寬自動（簡單處理）
    for col in ws.columns:
        max_len = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)
    wb.save(path)


if not SKIP_DATA_REGEN:
    # --- 01_生產異常紀錄.xlsx（原始檔，拿掉分類 C） ---
    raw_df = pd.DataFrame([{k: v for k, v in a.items() if k != "異常類型"} for a in anomalies])
    _write_plain(OUT / "01_生產異常紀錄.xlsx", raw_df, sheet_name="異常紀錄")

    # 加點「亂」：每 30 筆插一個空白列，作業員備註部分清空
    wb = load_workbook(OUT / "01_生產異常紀錄.xlsx")
    ws = wb["異常紀錄"]
    # 備註欄隨機清空 15%
    note_col = None
    for i, c in enumerate(ws[1], start=1):
        if c.value == "作業員備註":
            note_col = i
            break
    if note_col:
        random.seed(7)
        for row_idx in range(2, ws.max_row + 1):
            if random.random() < 0.15:
                ws.cell(row=row_idx, column=note_col).value = None
    wb.save(OUT / "01_生產異常紀錄.xlsx")


    # --- 02_設備主檔.xlsx（加合併儲存格，按廠區分組） ---
    eq_df_sorted = sorted(equipments, key=lambda x: (x["所在廠區"], x["設備編號"]))
    wb = Workbook()
    ws = wb.active
    ws.title = "設備清單"

    # Title row
    ws["A1"] = "設備主檔（2026 Q1）"
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A1:F1")
    ws["A1"].alignment = Alignment(horizontal="center")

    # Header
    headers = ["設備編號", "設備名稱", "設備類型", "製造商", "購置日期", "所在廠區"]
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=i, value=h)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="D9E1F2")

    # 分組寫入：每廠區前加一個 section header（合併儲存格）
    row_i = 4
    current_fac = None
    for e in eq_df_sorted:
        if e["所在廠區"] != current_fac:
            current_fac = e["所在廠區"]
            ws.merge_cells(start_row=row_i, start_column=1, end_row=row_i, end_column=6)
            c = ws.cell(row=row_i, column=1, value=f"▼ {current_fac}")
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="4472C4")
            c.alignment = Alignment(horizontal="left")
            row_i += 1
        for i, h in enumerate(headers, start=1):
            ws.cell(row=row_i, column=i, value=e[h])
        row_i += 1

    for col_letter, width in zip("ABCDEF", [12, 20, 14, 14, 14, 10]):
        ws.column_dimensions[col_letter].width = width
    wb.save(OUT / "02_設備主檔.xlsx")


    # --- 03_產線主檔.xlsx（加公式欄位） ---
    line_df = pd.DataFrame(product_lines)
    # 增加「單班預期產能」= 產能 × 8 小時
    _write_plain(OUT / "03_產線主檔.xlsx", line_df, sheet_name="產線清單")
    # 用 openpyxl 加公式
    wb = load_workbook(OUT / "03_產線主檔.xlsx")
    ws = wb["產線清單"]
    ws.cell(row=1, column=7, value="單班預期產能_件")
    ws.cell(row=1, column=7).font = Font(bold=True)
    ws.cell(row=1, column=7).fill = PatternFill("solid", fgColor="D9E1F2")
    for r in range(2, ws.max_row + 1):
        ws.cell(row=r, column=7, value=f"=F{r}*8")
    ws.column_dimensions["G"].width = 18
    wb.save(OUT / "03_產線主檔.xlsx")
else:
    print("✓ 偵測到 04_整理總表與分析.xlsx 已存在")
    print("  → 跳過 01-04 資料重生（保留你對 04 的編輯與新增頁）")
    print("  → 只重建 charts/*.png 與 05/06 PPT")
    print("  要強制重生請加 --force")


# ============================================================
# 4. 整理總表（04）：merge + pivots + 分類 C 保留
# ============================================================

# 日期統一為 date object
def normalize_date(s):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(str(s), fmt).date()
        except Exception:
            continue
    return None


if SKIP_DATA_REGEN:
    # 從磁碟讀使用者現有的 04 總表
    master_df = pd.read_excel(
        OUT / "04_整理總表與分析.xlsx",
        sheet_name="總表",
        parse_dates=["日期"],
    )
    # 若使用者沒有「月份」欄（例如他只存了 總表 的子集），補一下
    if "月份" not in master_df.columns:
        master_df["月份"] = master_df["日期"].dt.strftime("%Y-%m")
else:
    master_rows = []
    eq_map = {e["設備編號"]: e for e in equipments}
    line_map = {l["產線編號"]: l for l in product_lines}

    for a in anomalies:
        e = eq_map[a["設備編號"]]
        l = line_map[a["產線編號"]]
        date_obj = normalize_date(a["日期"])
        master_rows.append({
            "紀錄編號": a["紀錄編號"],
            "日期": date_obj,
            "月份": date_obj.strftime("%Y-%m") if date_obj else "",
            "班別": a["班別"],
            "所在廠區": e["所在廠區"],
            "產線編號": a["產線編號"],
            "產線名稱": l["產線名稱"],
            "主要產品": l["主要產品"],
            "產線負責人": l["產線負責人"],
            "設備編號": a["設備編號"],
            "設備名稱": e["設備名稱"],
            "設備類型": e["設備類型"],
            "製造商": e["製造商"],
            "異常描述": a["異常描述"],
            "作業員備註": a["作業員備註"],
            "異常類型": a["異常類型"],
            "停機時間_分鐘": a["停機時間_分鐘"],
            "損失產能_件": a["損失產能_件"],
            "停機成本_估算": a["損失產能_件"] * 75,  # 假設單件成本 75 元
            "回報人": a["回報人"],
        })
    master_df = pd.DataFrame(master_rows).sort_values("日期").reset_index(drop=True)


# --- 樞紐 ---
pivot_factory_month = master_df.pivot_table(
    index="所在廠區", columns="月份", values="停機時間_分鐘", aggfunc="sum", fill_value=0
)
pivot_type_cat = master_df.pivot_table(
    index="設備類型", columns="異常類型", values="紀錄編號", aggfunc="count", fill_value=0
)
pivot_shift_cat = master_df.pivot_table(
    index="班別", columns="異常類型", values="停機時間_分鐘", aggfunc="sum", fill_value=0
)


# --- 寫入 04 檔（只在非跳過模式） ---
if not SKIP_DATA_REGEN:
    out4 = OUT / "04_整理總表與分析.xlsx"
    with pd.ExcelWriter(out4, engine="openpyxl") as xw:
        master_df.to_excel(xw, sheet_name="總表", index=False)
        pivot_factory_month.to_excel(xw, sheet_name="Pivot_廠區月份")
        pivot_type_cat.to_excel(xw, sheet_name="Pivot_設備類型與異常")
        pivot_shift_cat.to_excel(xw, sheet_name="Pivot_班別與異常")

    # header 樣式
    wb = load_workbook(out4)
    for name in wb.sheetnames:
        ws = wb[name]
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="D9E1F2")
        # 欄寬
        for col in ws.columns:
            letter = col[0].column_letter
            max_len = max(len(str(c.value)) if c.value is not None else 0 for c in col[:100])
            ws.column_dimensions[letter].width = min(max_len + 2, 30)
    wb.save(out4)


# ============================================================
# 5. 產生 PNG 圖表
# ============================================================

def _save_chart_bar(df, title, ylabel, filename, stacked=False):
    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=150)
    df.plot(kind="bar", ax=ax, stacked=stacked, edgecolor="white", width=0.7)
    ax.set_title(title, fontsize=14, pad=14)
    ax.set_ylabel(ylabel)
    ax.set_xlabel("")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(loc="upper right", frameon=False)
    plt.xticks(rotation=0)
    plt.tight_layout()
    plt.savefig(CHARTS / filename, dpi=150, bbox_inches="tight")
    plt.close()


_save_chart_bar(
    pivot_factory_month, "各廠區 Q1 月份停機時間分佈", "停機時間（分鐘）",
    "chart_factory_monthly.png",
)
_save_chart_bar(
    pivot_type_cat, "各設備類型之異常類型分佈", "次數",
    "chart_type_vs_category.png", stacked=True,
)
_save_chart_bar(
    pivot_shift_cat, "班別 × 異常類型 停機時間", "停機時間（分鐘）",
    "chart_shift_vs_category.png", stacked=True,
)

# 圓餅：整體異常類型佔比
fig, ax = plt.subplots(figsize=(7, 7), dpi=150)
cat_totals = master_df.groupby("異常類型")["紀錄編號"].count().sort_values(ascending=False)
colors = ["#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#70AD47"]
ax.pie(
    cat_totals, labels=cat_totals.index, autopct="%1.1f%%",
    startangle=90, colors=colors,
    wedgeprops={"edgecolor": "white", "linewidth": 2},
)
ax.set_title("異常類型總體分佈（Q1）", fontsize=14, pad=14)
plt.tight_layout()
plt.savefig(CHARTS / "chart_category_pie.png", dpi=150, bbox_inches="tight")
plt.close()


# ============================================================
# 6. PPT 設計系統：色票、尺寸、三種裝飾樣式
# ============================================================

# 色票（之後若要改風格集中改這裡）
NAVY_DARK = RGBColor(0x0E, 0x1E, 0x3A)    # 封面/封底背景
NAVY = RGBColor(0x1F, 0x3A, 0x66)          # 主頁 header 色塊
AMBER = RGBColor(0xE8, 0xAD, 0x42)         # 強調色
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TEXT_DARK = RGBColor(0x22, 0x22, 0x22)
TEXT_MUTED = RGBColor(0x6B, 0x6B, 0x6B)
PH_GRAY = RGBColor(0x99, 0x99, 0x99)       # placeholder 文字色（淺底用）

SLIDE_W = Cm(33.867)   # 16:9
SLIDE_H = Cm(19.05)


def _set_slide_bg(slide, rgb):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb


def _add_rect(slide, left, top, width, height, fill_rgb=None, line_rgb=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    if fill_rgb is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill_rgb
    if line_rgb is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line_rgb
    shape.text_frame.clear()
    return shape


def _apply_cover_design(slide):
    """封面：深色底 + 左側琥珀豎條 + 底部琥珀細線。"""
    _set_slide_bg(slide, NAVY_DARK)
    _add_rect(slide, Cm(2), Cm(2), Cm(0.3), Cm(8), fill_rgb=AMBER)
    _add_rect(slide, Cm(2), Cm(17.5), Cm(29.867), Cm(0.1), fill_rgb=AMBER)


def _apply_body_design(slide):
    """主頁：white 底 + 頂部 navy header 色塊 + 右上琥珀點綴 + 底部細線。"""
    _set_slide_bg(slide, WHITE)
    _add_rect(slide, Cm(0), Cm(0), SLIDE_W, Cm(2.2), fill_rgb=NAVY)
    _add_rect(slide, Cm(32.1), Cm(0.7), Cm(0.8), Cm(0.8), fill_rgb=AMBER)
    _add_rect(slide, Cm(1.5), Cm(18.3), Cm(30.867), Cm(0.05), fill_rgb=AMBER)


def _apply_back_cover_design(slide):
    """封底：深色底 + 頂部橫線 + 右側豎條（與封面對稱反轉）。"""
    _set_slide_bg(slide, NAVY_DARK)
    _add_rect(slide, Cm(2), Cm(1.5), Cm(29.867), Cm(0.1), fill_rgb=AMBER)
    _add_rect(slide, Cm(31.567), Cm(9), Cm(0.3), Cm(8), fill_rgb=AMBER)


# ============================================================
# 7. PPT helper：文字框 與 placeholder 框
# ============================================================

def _set_text(tf, text, size=18, bold=False, color=TEXT_DARK,
              align=PP_ALIGN.LEFT, name="PingFang TC"):
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = name


def _add_slide(prs, layout_idx=6):
    return prs.slides.add_slide(prs.slide_layouts[layout_idx])


def _add_text_box(slide, left, top, width, height, text, **kwargs):
    tb = slide.shapes.add_textbox(left, top, width, height)
    _set_text(tb.text_frame, text, **kwargs)
    return tb


def _add_placeholder_box(slide, left, top, width, height, token, hint="", on_dark=False):
    """畫個虛矩形當 placeholder；on_dark 為深色底時用白色字與白色邊框。"""
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    box.fill.background()
    if on_dark:
        box.line.color.rgb = WHITE
        token_color = WHITE
        hint_color = RGBColor(0xDD, 0xDD, 0xDD)
    else:
        box.line.color.rgb = RGBColor(0xBB, 0xBB, 0xBB)
        token_color = PH_GRAY
        hint_color = RGBColor(0xBB, 0xBB, 0xBB)
    box.line.width = Pt(0.75)
    tf = box.text_frame
    tf.margin_left = Inches(0.15)
    tf.margin_top = Inches(0.15)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = True
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r1 = p.add_run()
    r1.text = f"{{{{{token}}}}}"
    r1.font.size = Pt(16)
    r1.font.bold = True
    r1.font.color.rgb = token_color
    r1.font.name = "Menlo"
    if hint:
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = hint
        r2.font.size = Pt(10)
        r2.font.color.rgb = hint_color
        r2.font.name = "PingFang TC"
    return box


def build_template(path):
    """建立具名 placeholder 模板（7 張：封面 + 5 主頁 + 封底）。"""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # --- slide 1: 封面 ---
    s = _add_slide(prs)
    _apply_cover_design(s)
    _add_placeholder_box(s, Cm(5), Cm(6), Cm(23.867), Cm(3.5),
                         "REPORT_TITLE", "報告主標題", on_dark=True)
    _add_placeholder_box(s, Cm(5), Cm(10.5), Cm(23.867), Cm(1.8),
                         "REPORT_SUBTITLE", "副標題", on_dark=True)
    _add_placeholder_box(s, Cm(5), Cm(14), Cm(11), Cm(1.2),
                         "REPORT_DATE", "報告日期", on_dark=True)
    _add_placeholder_box(s, Cm(17.867), Cm(14), Cm(11), Cm(1.2),
                         "AUTHOR", "製表人/部門", on_dark=True)

    # --- slide 2–6: 主頁 ---
    body_pages = [
        ("SECTION_TITLE_1", [
            ("OVERVIEW_CHART", "主圖（圓餅）", Cm(1.5), Cm(3.2), Cm(14), Cm(13)),
            ("OVERVIEW_BULLETS", "重點條列（5–7 點摘要）", Cm(17), Cm(3.2), Cm(15.367), Cm(13)),
        ]),
        ("SECTION_TITLE_2", [
            ("ANALYSIS1_CHART", "各廠區月份停機時間趨勢圖", Cm(1.5), Cm(3.2), Cm(20), Cm(13)),
            ("ANALYSIS1_COMMENT", "分析文字（3–5 行）", Cm(22.5), Cm(3.2), Cm(9.867), Cm(13)),
        ]),
        ("SECTION_TITLE_3", [
            ("ANALYSIS2_CHART", "設備類型 × 異常類型堆疊圖", Cm(1.5), Cm(3.2), Cm(20), Cm(13)),
            ("ANALYSIS2_COMMENT", "分析文字", Cm(22.5), Cm(3.2), Cm(9.867), Cm(13)),
        ]),
        ("SECTION_TITLE_4", [
            ("ANALYSIS3_CHART", "班別 × 異常類型堆疊圖", Cm(1.5), Cm(3.2), Cm(20), Cm(13)),
            ("ANALYSIS3_COMMENT", "分析文字", Cm(22.5), Cm(3.2), Cm(9.867), Cm(13)),
        ]),
        ("SECTION_TITLE_5", [
            ("CONCLUSION_BULLETS", "結論重點（5 點）", Cm(1.5), Cm(3.2), Cm(30.867), Cm(7.5)),
            ("ACTION_ITEMS", "行動項目（3 點）", Cm(1.5), Cm(11.2), Cm(30.867), Cm(5.5)),
        ]),
    ]
    for title_token, boxes in body_pages:
        s = _add_slide(prs)
        _apply_body_design(s)
        # Header 色塊內的標題 placeholder（深色底 → on_dark）
        _add_placeholder_box(s, Cm(1.5), Cm(0.45), Cm(28), Cm(1.3),
                             title_token, "區塊標題", on_dark=True)
        for token, hint, x, y, w, h in boxes:
            _add_placeholder_box(s, x, y, w, h, token, hint)

    # --- slide 7: 封底 ---
    s = _add_slide(prs)
    _apply_back_cover_design(s)
    _add_placeholder_box(s, Cm(5), Cm(6), Cm(23.867), Cm(3.5),
                         "CLOSING_TITLE", "結尾主標（如：報告完成）", on_dark=True)
    _add_placeholder_box(s, Cm(5), Cm(10.5), Cm(23.867), Cm(2),
                         "CLOSING_SUBTITLE", "副標（如：感謝聆聽 / Q&A）", on_dark=True)
    _add_placeholder_box(s, Cm(5), Cm(14), Cm(23.867), Cm(2),
                         "CLOSING_CONTACT", "聯絡資訊 / 部門", on_dark=True)

    prs.save(path)


build_template(OUT / "05_報告模板.pptx")


# ============================================================
# 7. PPT 填好版（模擬 agent 產出的「最終 PPT」）
# ============================================================

def _add_bullets(slide, left, top, width, height, items, size=14, first_bold=False):
    """items 可以是 [str] 或 [(text, is_bold)]；回傳 textbox。"""
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.clear()
    for i, it in enumerate(items):
        if isinstance(it, tuple):
            text, bold = it
        else:
            text, bold = it, (first_bold and i == 0)
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = f"• {text}"
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = NAVY if bold else TEXT_DARK
        r.font.name = "PingFang TC"
        p.space_after = Pt(10)
    return tb


def build_filled(path):
    """套同一套裝飾的填好版（7 張）。"""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # --- slide 1: 封面 ---
    s = _add_slide(prs)
    _apply_cover_design(s)
    _add_text_box(s, Cm(5), Cm(6.3), Cm(23.867), Cm(3),
                  "2026 Q1 生產異常分析報告", size=40, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    _add_text_box(s, Cm(5), Cm(10.8), Cm(23.867), Cm(1.5),
                  "廠區 A / 廠區 B 合併報告", size=20, color=AMBER, align=PP_ALIGN.CENTER)
    _add_text_box(s, Cm(5), Cm(14.2), Cm(11), Cm(1.2),
                  "報告日期：2026-04-15", size=13, color=WHITE)
    _add_text_box(s, Cm(17.867), Cm(14.2), Cm(11), Cm(1.2),
                  "製表：生產管理部", size=13, color=WHITE, align=PP_ALIGN.RIGHT)

    # --- slide 2: 總覽 ---
    s = _add_slide(prs)
    _apply_body_design(s)
    _add_text_box(s, Cm(1.5), Cm(0.55), Cm(28), Cm(1.3),
                  "Q1 異常總覽", size=24, bold=True, color=WHITE)
    s.shapes.add_picture(str(CHARTS / "chart_category_pie.png"),
                         Cm(1.5), Cm(3.2), Cm(14), Cm(13))
    _add_bullets(s, Cm(17), Cm(3.5), Cm(15.367), Cm(13), [
        ("Q1 共發生 200 件異常，累積停機約 22,450 分鐘", True),
        "公用系統（22.5%）為最大宗，次為設備故障（25%）",
        "廠區 A 較廠區 B 停機時間高約 18%",
        "2 月份為停機高峰，與設備集中保養週期吻合",
        "人為疏失佔比 15%，建議加強 SOP 教育訓練",
        "品質異常損失金額最高（單件成本影響大）",
    ], size=15)

    # --- slide 3: 廠區月份 ---
    s = _add_slide(prs)
    _apply_body_design(s)
    _add_text_box(s, Cm(1.5), Cm(0.55), Cm(28), Cm(1.3),
                  "各廠區月份停機時間分佈", size=24, bold=True, color=WHITE)
    s.shapes.add_picture(str(CHARTS / "chart_factory_monthly.png"),
                         Cm(1.5), Cm(3.2), Cm(20), Cm(11))
    _add_bullets(s, Cm(22.5), Cm(3.5), Cm(9.867), Cm(13), [
        "廠區 A 三個月停機總時數均高於 B",
        "2 月份為兩廠區共同高峰，推測與春節前後人力調度有關",
        "建議：檢視 2 月份排程，分散保養與試車",
    ], size=13)

    # --- slide 4: 設備類型 × 異常 ---
    s = _add_slide(prs)
    _apply_body_design(s)
    _add_text_box(s, Cm(1.5), Cm(0.55), Cm(28), Cm(1.3),
                  "設備類型 × 異常類型分佈", size=24, bold=True, color=WHITE)
    s.shapes.add_picture(str(CHARTS / "chart_type_vs_category.png"),
                         Cm(1.5), Cm(3.2), Cm(20), Cm(11))
    _add_bullets(s, Cm(22.5), Cm(3.5), Cm(9.867), Cm(13), [
        "射出機異常次數最高，以設備故障為主",
        "CNC 加工機品質異常比例偏高，需關注刀具壽命管理",
        "輸送設備以公用系統影響居多（氣壓不穩）",
        "建議：射出機納入預測性保養試點",
    ], size=13)

    # --- slide 5: 班別 ---
    s = _add_slide(prs)
    _apply_body_design(s)
    _add_text_box(s, Cm(1.5), Cm(0.55), Cm(28), Cm(1.3),
                  "班別 × 異常類型停機分析", size=24, bold=True, color=WHITE)
    s.shapes.add_picture(str(CHARTS / "chart_shift_vs_category.png"),
                         Cm(1.5), Cm(3.2), Cm(20), Cm(11))
    _add_bullets(s, Cm(22.5), Cm(3.5), Cm(9.867), Cm(13), [
        "晚班停機時間明顯高於日班",
        "晚班人為疏失比例約為日班 2 倍",
        "建議：加強晚班值班主管巡檢頻率與 SOP 複訓",
    ], size=13)

    # --- slide 6: 結論 ---
    s = _add_slide(prs)
    _apply_body_design(s)
    _add_text_box(s, Cm(1.5), Cm(0.55), Cm(28), Cm(1.3),
                  "結論與行動方案", size=24, bold=True, color=WHITE)
    conc = s.shapes.add_textbox(Cm(1.5), Cm(3.5), Cm(30.867), Cm(13))
    tf = conc.text_frame
    tf.word_wrap = True
    tf.clear()
    items = [
        ("公用系統佔比最高", "應優先投資廠務穩定性（備援壓縮機、UPS）"),
        ("晚班異常密度偏高", "建議管理層針對夜班加強訓練與督導"),
        ("2 月為停機高峰", "應重新檢視保養排程避免疊加"),
        ("射出機設備故障率偏高", "導入預測性保養試點"),
        ("人為疏失仍佔 15%", "建議 Q2 啟動全廠 SOP 複訓計畫"),
    ]
    for i, (title, desc) in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r1 = p.add_run()
        r1.text = f"{i+1}. {title}"
        r1.font.size = Pt(15)
        r1.font.bold = True
        r1.font.color.rgb = NAVY
        r1.font.name = "PingFang TC"
        r2 = p.add_run()
        r2.text = f"  —  {desc}"
        r2.font.size = Pt(13)
        r2.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
        r2.font.name = "PingFang TC"
        p.space_after = Pt(12)

    # --- slide 7: 封底 ---
    s = _add_slide(prs)
    _apply_back_cover_design(s)
    _add_text_box(s, Cm(5), Cm(6.3), Cm(23.867), Cm(3),
                  "報告完成", size=44, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    _add_text_box(s, Cm(5), Cm(10.8), Cm(23.867), Cm(1.8),
                  "感謝聆聽  |  Q & A", size=22, color=AMBER, align=PP_ALIGN.CENTER)
    _add_text_box(s, Cm(5), Cm(14.2), Cm(23.867), Cm(1.5),
                  "生產管理部 · 2026-04-15", size=14, color=WHITE, align=PP_ALIGN.CENTER)

    prs.save(path)


build_filled(OUT / "06_填好的範例.pptx")

print("\n=== 生成完成 ===")
for f in sorted(OUT.glob("*")):
    if f.is_file():
        print(f"  {f.name}  ({f.stat().st_size // 1024} KB)")
for f in sorted(CHARTS.glob("*.png")):
    print(f"  charts/{f.name}  ({f.stat().st_size // 1024} KB)")
