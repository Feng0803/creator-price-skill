# 內政部實價登錄更新 Google Sheet 操作 prompt

這份文件整理使用 `lvr-land-vendor-sheet` skill 更新最新一期內政部實價登錄資料的操作流程。適合剛下載專案的人照著使用。

## 1. 先取得 Google Sheet 的 spreadsheet ID

打開目標 Google Sheet，網址通常長這樣：

```text
https://docs.google.com/spreadsheets/d/<SPREADSHEET_ID>/edit?gid=2129313884#gid=2129313884
```

`/d/` 和 `/edit` 中間那段就是 spreadsheet ID。

範例：

```text
https://docs.google.com/spreadsheets/d/1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI/edit?gid=2129313884#gid=2129313884
```

spreadsheet ID 是：

```text
1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI
```

如果不確定，也可以先問 Codex：

```text
這份 Google Sheet 的 spreadsheet ID 是什麼？
<貼上 Google Sheet URL>
```

## 2. 先執行 dry-run，不要寫入

把下面 prompt 貼給 Codex，記得把 `<SPREADSHEET_ID>` 換成你的目標 spreadsheet ID。

```text
請使用 skill，更新最新一期內政部實價登錄資料，spread id 為 <SPREADSHEET_ID>。
先執行 dry-run，先不要寫入 Google Sheet。
等我確認後，再寫入。

請回報：
本地新增資料筆數,
主建物佔比補值狀況,
雲端去重結果,
若 apply，實際待插入幾筆
```

實際範例：

```text
請使用 skill，更新最新一期內政部實價登錄資料，spread id 為 1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI。
先執行 dry-run，先不要寫入 Google Sheet。
等我確認後，再寫入。

請回報：
本地新增資料筆數,
主建物佔比補值狀況,
雲端去重結果,
若 apply，實際待插入幾筆
```

dry-run 時，Codex 應該只做這些事：

- 下載或讀取最新一期內政部實價登錄資料
- 轉換出台北市預售屋候選資料
- 用官方 QueryPrice 補 `主建物佔比`
- 只讀 Google Sheet 做雲端去重
- 回報如果真的 apply，會插入幾筆

dry-run 不應該寫入 Google Sheet。

## 3. 檢查 dry-run 回報

確認 Codex 回報中至少有這幾項：

```text
本地新增資料筆數：<N>
主建物佔比補值：<補到幾筆 / 總筆數>
雲端去重：<已存在幾筆、待插入幾筆>
若 apply，實際待插入：<N> 筆
Target range: Data!C2:T<end>
```

也要注意：

- 如果 `若 apply，實際待插入` 是 `0`，通常不用寫入。
- 如果有待插入資料，確認資料看起來正確。
- 確認 Codex 有檢查 `Data!A2:B2` 和 `Data!U2:Y2` 的公式錨點。
- 寫入範圍應該是 `Data!C:T`，不應該整列插入，也不應該寫 `Data!A:B` 或 `Data!U:Y` 的資料值。

## 4. 確認後才寫入

dry-run 沒問題後，再回覆 Codex：

```text
可寫入資料
```

或：

```text
確認，請寫入 Google Sheet
```

Codex 寫入時應該做：

- 只在 `Data!C:T` 第 2 列插入新資料
- 不插入整列
- 不覆蓋整張 `Data!A:Y`
- 寫入後重設或確認 `Data!A2:B2`、`Data!U2:Y2` 的 ARRAYFORMULA
- 重新讀取 `Data` 和 `Progress` 驗證公式有正常計算

## 5. 寫入後應看到的回報

寫入完成後，Codex 應該回報類似：

```text
已寫入完成。

寫入內容：
- 插入位置：Data!C2:T2
- 插入筆數：1
- 新增資料：<建案名稱 / 棟及號 / 交易日期 / 總價>

驗證結果：
- Data!A2:B2 公式正常
- Data!U2:Y2 公式正常
- Progress 已重新計算
- 沒有寫入 Progress
- 沒有插入整列，只操作 Data!C:T
```

## 6. 常見注意事項

- 一定要確認 spreadsheet ID 是正確的，不要只看檔名。
- 同一份資料可能存在於不同測試表或副本，spreadsheet ID 不同就是不同檔。
- 如果 `縣市`、`行政區`、`交易年月`、`單價`、`面積`、`樓層`、`樓高` 是空的，通常代表公式錨點 `Data!A2:B2` 或 `Data!U2:Y2` 壞掉或被清掉。
- 寫入前一定先 dry-run。
- dry-run 回報後要人工確認，再讓 Codex 寫入。

