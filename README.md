# 內政部實價登錄更新 Google Sheet 操作手冊

這份文件給使用 `lvr-land-vendor-sheet` skill 的人看。目標是把內政部實價登錄預售屋資料整理成廠商 Google Sheet 的格式，先 dry-run 檢查，再經確認後寫入。

正式寫入前一定要先 dry-run。不要要求 Codex 直接 apply。

## 這個 skill 會做什麼

- 下載或讀取最新一期內政部實價登錄資料。
- 篩選支援縣市的預售屋資料。
- 轉成廠商 Google Sheet detail tab 的格式。
- 用 `references/project-name-aliases.json` 修正已知的建案名稱亂碼或 `?` 字。
- 用官方 QueryPrice 補 `主建物佔比`。
- 和雲端 Google Sheet 既有資料去重。
- 寫入時只操作 detail tab 的 `C:T` 欄，不覆蓋公式欄。

## 支援城市

| 城市 | Google Sheet tab |
| --- | --- |
| 台北市 | `Data` |
| 新北市 | `新北市` |
| 桃園市 | `桃園市` |
| 新竹市 | `新竹市` |
| 新竹縣 | `新竹縣` |
| 台中市 | `台中市` |
| 台南市 | `台南市` |
| 高雄市 | `高雄市` |

如果沒有指定城市，skill 會以台北市 / `Data` 為預設。建議每次明確指定城市。

## 1. 取得 Google Sheet spreadsheet ID

打開目標 Google Sheet，網址通常長這樣：

```text
https://docs.google.com/spreadsheets/d/<SPREADSHEET_ID>/edit
```

`/d/` 和 `/edit` 中間那段就是 spreadsheet ID。

範例：

```text
https://docs.google.com/spreadsheets/d/1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI/edit
```

spreadsheet ID 是：

```text
1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI
```

## 2. 設定 Google Sheets API 權限

apply 寫入 Google Sheet 時需要 Google Sheets API 權限。建議使用 Service Account，因為比較適合自動化，也方便交接。

### 2.1 啟用 Google Sheets API

到 Google Cloud Console：

```text
https://console.cloud.google.com/
```

建立或選擇一個 Project，搜尋並啟用：

```text
Google Sheets API
```

只更新 Google Sheet 時，不需要額外啟用 Google Drive API。

### 2.2 建立 Service Account

在 Google Cloud Console 進入：

```text
IAM & Admin -> Service Accounts
```

建立一個 service account，例如：

```text
lvr-sheet-updater
```

### 2.3 下載 JSON key

進入該 service account 的詳細頁：

```text
Keys -> Add key -> Create new key -> JSON
```

下載後會得到一個 `.json` 憑證檔。請放在 repo 和 skill 資料夾外，例如：

```text
C:\Users\<你的使用者名稱>\secrets\lvr-service-account.json
```

不要提交到 git。

### 2.4 把 Google Sheet 分享給 Service Account

打開 JSON，找到：

```json
"client_email": "xxxxx@xxxxx.iam.gserviceaccount.com"
```

到目標 Google Sheet，按右上角 `Share`，把這個 `client_email` 加入，權限設為 `Editor`。

如果沒有分享給 service account，驗證和寫入都會失敗。

### 2.5 安裝 Python 依賴

`<INSTALLED_SKILL_DIR>` 代表平台安裝後的 skill 資料夾，也就是包含 `SKILL.md`、`scripts/`、`references/` 的資料夾。不要寫死成開發時的 `skill_creator\lvr-land-vendor-sheet` 路徑；在 Codex、Claude Code 或其他平台中，請使用該平台提供或安裝後實際存在的 skill/package 路徑。

底下的安裝與驗證步驟可以交給 AI agent 執行。

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
python -m pip install -r "$SkillDir\scripts\requirements.txt"
```

如果使用 virtual environment：

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$Python = "<你的 venv Python 路徑>"
& $Python -m pip install -r "$SkillDir\scripts\requirements.txt"
```

### 2.6 驗證權限

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$SpreadsheetId = "<SPREADSHEET_ID>"
$CredentialPath = "<SERVICE_ACCOUNT_JSON_PATH>"

python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id $SpreadsheetId --credentials $CredentialPath
```

成功時會看到類似：

```json
{
  "ok": true,
  "title": "你的試算表名稱",
  "sheets": [
    {
      "title": "Data"
    }
  ]
}
```

看到 `"ok": true` 才代表可以進入 dry-run 或 apply 流程。

## 3. 先執行 dry-run

把下面 prompt 貼給 Codex 或 Claude Code。

單一城市範例：

```text
請使用 lvr-land-vendor-sheet skill，更新最新一期內政部實價登錄預售屋資料。

spreadsheet id 是 <SPREADSHEET_ID>。
城市：新竹市。
Service Account JSON 路徑：<SERVICE_ACCOUNT_JSON_PATH>。

請先執行 dry-run，不要寫入 Google Sheet。
請回報：
- 本地新增資料筆數
- 建案名稱是否還有未處理的 ?
- 雲端去重結果
- 如果 apply，實際待插入幾筆
- 目標寫入範圍
- 主建物佔比補值數量與空白數量
- 使用 references/project-name-aliases.json 改名過的建案中，住宅大樓/華廈且住家用的資料，主建物佔比是否都已補上
- 如果仍有主建物佔比空白，請列出是否屬於官方 QueryPrice 本身沒有 bs 的類型，例如廠辦、商辦、透天厝或住商用

如果建案名稱仍含 ?，或原本由 ? 改名的住宅案仍缺主建物佔比，請不要 apply，先修正 mapping 或比對邏輯後重新 dry-run。
```

多城市範例：

```text
請使用 lvr-land-vendor-sheet skill，更新最新一期內政部實價登錄預售屋資料。

spreadsheet id 是 <SPREADSHEET_ID>。
城市：新北市、桃園市、高雄市。
Service Account JSON 路徑：<SERVICE_ACCOUNT_JSON_PATH>。

請先執行 dry-run，不要寫入 Google Sheet。
請逐城市回報待插入筆數、主建物佔比補值數量與空白數量、雲端去重結果和目標寫入範圍。
也請確認建案名稱是否仍含 ?，以及使用 references/project-name-aliases.json 改名過的建案中，住宅大樓/華廈且住家用的資料，主建物佔比是否都已補上。
如果仍有主建物佔比空白，請列出是否屬於官方 QueryPrice 本身沒有 bs 的類型，例如廠辦、商辦、透天厝或住商用。
如果建案名稱仍含 ?，或原本由 ? 改名的住宅案仍缺主建物佔比，請不要 apply，先修正 mapping 或比對邏輯後重新 dry-run。
```

全部城市範例：

```text
請使用 lvr-land-vendor-sheet skill，更新全部支援城市的最新一期內政部實價登錄預售屋資料。

spreadsheet id 是 <SPREADSHEET_ID>。
Service Account JSON 路徑：<SERVICE_ACCOUNT_JSON_PATH>。

請先執行 dry-run，不要寫入 Google Sheet。
請逐城市回報：
- 本地新增筆數
- 雲端已存在筆數
- 實際待插入筆數
- 目標寫入範圍
- 主建物佔比補值數量與空白數量
- 建案名稱是否仍含 ?
- 使用 references/project-name-aliases.json 改名過的建案中，住宅大樓/華廈且住家用的資料，主建物佔比是否都已補上
- 如果仍有主建物佔比空白，請列出是否屬於官方 QueryPrice 本身沒有 bs 的類型，例如廠辦、商辦、透天厝或住商用

如果建案名稱仍含 ?，或原本由 ? 改名的住宅案仍缺主建物佔比，請不要 apply，先修正 mapping 或比對邏輯後重新 dry-run。
dry-run 確認沒問題後，等我明確回覆「上傳」才執行 apply。
```

dry-run 不應該寫入 Google Sheet。

## 4. 檢查 dry-run 回報

dry-run 回報至少要包含：

```text
Local new rows: <N>
Already exists in cloud: <X>
Rows to insert: <N-X>
Insert position: top
Target range: <TargetSheet>!C2:T<end>
```

也要確認：

- `Rows to insert` 如果是 `0`，通常不用寫入。
- 建案名稱沒有尚未處理的 `?`。
- `主建物佔比` 是用官方 QueryPrice 補值，沒有從舊 workbook 亂補。
- 使用 `references/project-name-aliases.json` 改名過的建案中，住宅大樓/華廈且住家用的資料，`主建物佔比` 都已補上。
- 若仍有 `主建物佔比` 空白，要確認是否屬於官方 QueryPrice 本身沒有 `bs` 的類型，例如廠辦、商辦、透天厝或住商用。
- 寫入範圍是 `<TargetSheet>!C:T`。
- 不應該整列插入。
- 不應該寫入 `<TargetSheet>!A:B` 或 `<TargetSheet>!U:Y` 的資料值。
- Codex 有檢查或準備修正 `<TargetSheet>!A2:B2` 和 `<TargetSheet>!U2:Y2` 的 ARRAYFORMULA。

## 5. 建案名稱含 `?` 時怎麼處理

有些內政部資料的建案名稱會出現 `?`，例如 `崧?`。這會影響去重，因為舊資料可能已經是正確名稱。不能直接把含 `?` 的建案名稱寫入 Google Sheet。

skill 會先套用：

```text
references/project-name-aliases.json
```

如果套用後仍有 `?`，dry-run 或 export 會失敗，並出現類似訊息：

```text
Unresolved project names contain '?': <建案名稱>. Add mappings to references/project-name-aliases.json, then rerun.
```

處理方式：

1. 不要 apply。
2. 不要加 `--allow-unknown-project-names`，除非你明確知道要接受含 `?` 的名稱。
3. 先查出正確建案名稱。
4. 把 mapping 加到 `references/project-name-aliases.json`。
5. 重新執行 dry-run。

mapping 格式範例：

```json
{
  "崧?": "崧喆",
  "衡?": "衡岄",
  "?捷橙品": "双捷橙品"
}
```

新增 mapping 時，key 要放「官方資料裡原本含 `?` 的名稱」，value 要放「要寫進 Google Sheet 的正確名稱」。

修正後的 dry-run 應該確認：

- `unresolved_project_name_count` 是 `0`。
- 新增資料裡的建案名稱已是正確名稱。
- 雲端去重結果合理，沒有因為名稱不同而重複插入。

## 6. 確認後才寫入

dry-run 檢查沒問題後，再回覆：

```text
確認，請寫入 Google Sheet
```

如果只要寫入特定城市，要講清楚：

```text
確認，請只寫入新竹市。
```

apply 時 Codex 應該做：

- 寫入前重新讀雲端資料並去重。
- 只在 `<TargetSheet>!C:T` 第 2 列插入新資料。
- 不插入整列。
- 不覆蓋整張 `<TargetSheet>!A:Y`。
- 不寫入 `Progress`。
- 寫入後重設或確認 `<TargetSheet>!A2:B2` 和 `<TargetSheet>!U2:Y2` 的 ARRAYFORMULA。
- 重新讀取目標 tab 和 `Progress` 做驗證。

## 7. 寫入後應看到的回報

寫入完成後，Codex 應該回報類似：

```text
已寫入完成。

寫入內容：
- 城市：新竹市
- 插入位置：新竹市!C2:T84
- 插入筆數：83
- 建案名稱未解析 ?：0
- 主建物佔比補值：81 / 83

驗證結果：
- 新竹市!A2:B2 公式正常
- 新竹市!U2:Y2 公式正常
- 沒有寫入 Progress
- 沒有插入整列，只操作 新竹市!C:T
```

## 常見問題

### `check_google_auth.py` 失敗

先檢查：

- Google Sheets API 是否已啟用。
- spreadsheet ID 是否貼錯。
- JSON key 路徑是否貼錯。
- Google Sheet 是否已分享給 JSON 裡的 `client_email`。
- 分享權限是否為 `Editor`。
- Python 依賴是否安裝在實際執行的 Python 環境。

### dry-run 說建案名稱還有 `?`

照「建案名稱含 `?` 時怎麼處理」那一節補 `references/project-name-aliases.json`，再重新 dry-run。

### `主建物佔比` 有些空白

這是允許的。只能使用官方資料或 QueryPrice 的 `bs` 值。QueryPrice 找不到或官方沒有值時，應該留白，不要從舊 workbook 推估或補值。

如果空白的資料集中在「被 `project-name-aliases.json` 改過名字的建案」，例如官方名稱含 `?`、寫入名稱已改成正確字，通常代表 QueryPrice 補值比對時沒有套用同一份 alias mapping。處理方式：

1. 確認 `references/project-name-aliases.json` 已包含該建案，例如 `"?捷橙品": "双捷橙品"`。
2. 重新執行 dry-run，讓 `fetch_lvr_details.py` 重新用 alias mapping 比對 QueryPrice。
3. 如果之前已有 detail cache，要求 Codex 加 `--refresh-details` 或重新整理 QueryPrice cache。
4. 確認 `detail_ratio_report.json` 的 `updated_with_official_detail_ratio` 有增加，且該建案不再出現在 `unmatched_samples`。

注意：正常更新流程只新增雲端尚未存在的交易。已經寫進 Google Sheet、但 `主建物佔比` 空白的舊列，不會因為重新 dry-run 自動被修改；它們需要另外執行明確的修復任務。要求 Codex 修復時，請說清楚城市、建案名稱、交易日期範圍，並要求它只更新目標 detail tab 的 `J` 欄空白值，不要改其他欄位。

### 寫入後公式欄看起來壞掉

檢查 `<TargetSheet>!A2:B2` 和 `<TargetSheet>!U2:Y2`。公式應該從 row 2 開始，例如 `E2:E`、`C2:C`、`F2:F`、`L2:L`，不應該變成 `E83:E` 這種被位移後的範圍。
