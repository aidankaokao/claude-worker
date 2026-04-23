---
name: build-master-table
description: 當使用者要求「建立總表」「合併 Excel」「merge 檔案」「做個整理表」時遵循。涵蓋 key 驗證（內容而非名稱）+ ask_user 確認計畫的完整流程。
---

# Build Master Table

## When To Use
使用者說：「建立總表」「合併這幾個檔」「做個整理表」「merge 多個 Excel」等。

## Standard Procedure (**務必按順序**)

### Step 1. 盤點檔案
先呼叫 `list_project_excels` 看專案裡有什麼檔。若使用者已明確指定，跳過這步。

### Step 2. 理解每份檔的 schema
對每份要參與合併的檔：
1. `inspect_excel(path)` 看所有分頁
2. 對要使用的分頁 `preview_sheet(path, sheet, rows=15)` 看實際資料

### Step 3. 找 key 候選（**不要只看欄位名**）
多份檔之間要合併，需要識別 join key。靠欄位名猜不可靠——A 檔叫 `設備ID`、B 檔叫 `設備編號`、但值可能是同一套。

**作法**：
1. 對每份檔中看起來像 key 的欄位（名稱含「編號」「ID」「代號」，或 dtype 是 int/object 且有 unique 特徵），逐一呼叫 `analyze_column(path, sheet, column)`
2. 看回傳的 `key_candidacy`：
   - `strong` = 全 unique 且無 null，高品質 key
   - `weak` = 大多 unique，勉強可用
   - `not_key` = 重複值多，不適合當 key

### Step 4. 驗證 key 真的能對上
只看 candidacy 不夠，還要看兩邊內容是否真的重疊。對每對要 join 的候選欄位：
```
find_join_overlap(left_path, left_sheet, left_col, right_path, right_sheet, right_col)
```
看 `recommendation`：
- `high_overlap`（≥80% 重疊）→ 可以 join
- `medium_overlap`（40-80%）→ 可以 join 但會有 null；取決於使用者目的
- `low_overlap`（<40%）→ 不適合，換候選或回報「這兩份沒有對應的 key」

### Step 5. 用 ask_user 確認計畫
**在呼叫 `merge_tables` 之前**，必須用 `ask_user` 跟使用者確認完整計畫。格式建議：

```
我準備這樣建立總表：
- 以 01_XX.xlsx 的「異常紀錄」為 fact 表（200 列）
- LEFT JOIN 02_XX.xlsx 的「設備清單」，on 設備編號 = 設備編號（重疊 100%）
- LEFT JOIN 03_XX.xlsx 的「產線清單」，on 產線編號 = 產線編號（重疊 100%）
- 預計產出 outputs/master_<timestamp>.xlsx

確認後開始執行嗎？
```
options 給：`["確認執行", "調整 key", "先看看細節再決定"]`

### Step 6. 執行合併
使用者確認後，呼叫：
```
merge_tables(
  base={"path": "...", "sheet": "..."},
  joins=[
    {"path": ..., "sheet": ..., "how": "left", "left_on": ..., "right_on": ...},
    ...
  ]
)
```

### Step 7. 回報結果
收到結果後，用簡短文字告訴使用者：
- 總表檔案路徑
- 原始 N 列 → 最終 N 列
- 加了哪些欄位
- 有沒有明顯的未配對（matched_rows < rows_before 很多）

## Common Mistakes to Avoid

- ❌ 直接呼叫 `merge_tables` 沒做 overlap 驗證
- ❌ 看兩個欄位名不同就以為不能 join（例：設備ID vs 設備編號，實際可能相通）
- ❌ 看兩個欄位名相同就直接用（例：兩份檔都有「編號」但意義不同）
- ❌ 沒先 ask_user 確認就動手（使用者要的 join 方向可能不同）
- ❌ merge 完沒回報結果，使用者不知道有沒有成功
