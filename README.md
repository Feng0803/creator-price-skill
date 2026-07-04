# 內政部實價登錄更新 Google Sheet 操作 prompt

這份文件整理使用 `lvr-land-vendor-sheet` skill 更新最新一期內政部實價登錄資料的操作流程。

## 1. 先取得 Google Sheet 的 spreadsheet ID

打開目標 Google Sheet，網址通常長這樣：

```text
https://docs.google.com/spreadsheets/d/<SPREADSHEET_ID>/
```

`/d/` 和 `/edit` 中間那段就是 spreadsheet ID。

範例：

```text
https://docs.google.com/spreadsheets/d/1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI/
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

## 2. 先完成 Service Account 設定

這個 skill 在 `apply` 寫入 Google Sheet 前，會使用 Google Sheets API。建議使用 Service Account，因為它適合自動化流程，也方便讓其他人用同一套步驟設定權限。

### 2.1 建立或選擇 Google Cloud Project

到 Google Cloud Console：

```text
https://console.cloud.google.com/
```

建立一個新的 Project，或選擇一個既有 Project。

### 2.2 啟用 Google Sheets API

在 Google Cloud Console 內搜尋：

```text
Google Sheets API
```

進入後按 `Enable` 啟用 API。

這個 skill 只需要 Google Sheets API。若只更新 Google Sheet，不需要額外啟用 Google Drive API。

### 2.3 建立 Service Account

在 Google Cloud Console 左側選單進入：

```text
IAM & Admin -> Service Accounts
```

按 `Create service account`，建立一個新的 service account。

名稱可以使用容易辨識的名字，例如：

```text
lvr-sheet-updater
```

建立完成後，進入該 service account 的詳細頁。

### 2.4 建立 JSON key

在 service account 詳細頁中，進入：

```text
Keys -> Add key -> Create new key -> JSON
```

下載後會得到一個 `.json` 憑證檔。

請把 JSON 放在 repo 外，例如：

```text
<你的憑證資料夾>\lvr-service-account.json
```

Windows 範例：

```text
C:\Users\<你的使用者名稱>\secrets\lvr-service-account.json
```

不要放在專案資料夾或 skill 資料夾裡，也不要提交到 git。

### 2.5 把 Google Sheet 分享給 Service Account

打開下載的 JSON，找到：

```json
"client_email": "xxxxx@xxxxx.iam.gserviceaccount.com"
```

到目標 Google Sheet，按右上角 `Share`，把這個 `client_email` 加入，權限設定為 `Editor`。

目標 Google Sheet 網址範例：

```text
https://docs.google.com/spreadsheets/d/<SPREADSHEET_ID>/edit
```

如果沒有把 Sheet 分享給 service account，驗證和寫入都會失敗。

### 2.6 安裝 Python 依賴 -- 底下可交給AI完成

回到這個專案根目錄，安裝 Google API 相關套件：

`<INSTALLED_SKILL_DIR>` 代表平台安裝後的 skill 資料夾，也就是包含 `SKILL.md`、`scripts/`、`references/` 的資料夾。不要寫死成開發時的 `skill_creator\lvr-land-vendor-sheet` 路徑；在 Codex、Claude Code 或其他平台中，請使用該平台提供或安裝後實際存在的 skill/package 路徑。

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
python -m pip install -r "$SkillDir\scripts\requirements.txt"
```

如果你要使用既有 virtual environment，請先把 `$Python` 改成該環境的 Python 路徑：

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$Python = "<你的 venv Python 路徑>"
& $Python -m pip install -r "$SkillDir\scripts\requirements.txt"
```

### 2.7 驗證 Service Account 可以讀取 Google Sheet

使用 `check_google_auth.py` 驗證：

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$SpreadsheetId = "<SPREADSHEET_ID>"
$CredentialPath = "<SERVICE_ACCOUNT_JSON_PATH>"

python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id $SpreadsheetId --credentials $CredentialPath
```

Windows 的 `$CredentialPath` 範例：

```powershell
$CredentialPath = "C:\Users\<你的使用者名稱>\secrets\lvr-service-account.json"
```

如果使用既有 virtual environment，請先把 `$Python` 改成該環境的 Python 路徑：

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$SpreadsheetId = "<SPREADSHEET_ID>"
$CredentialPath = "<SERVICE_ACCOUNT_JSON_PATH>"
$Python = "<你的 venv Python 路徑>"

& $Python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id $SpreadsheetId --credentials $CredentialPath
```

成功時，輸出會看到類似：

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

看到 `"ok": true` 就代表 Service Account 設定完成。

之後請把 JSON 路徑提供給 Codex，執行更新時會使用：

```powershell
--credentials "<SERVICE_ACCOUNT_JSON_PATH>"
```

### 2.8 如果驗證失敗

常見原因：

- Google Sheets API 還沒有啟用。
- spreadsheet ID 貼錯。
- JSON key 路徑貼錯。
- 目標 Google Sheet 沒有分享給 JSON 裡的 `client_email`。
- 分享權限不是 `Editor`。
- Python 依賴尚未安裝在實際執行的 Python 環境裡。

修正後，重新執行 `check_google_auth.py`，直到看到 `"ok": true`。

## 3. 先執行 dry-run，不要寫入

把下面 prompt 貼給 Claude Code/Codex，記得把 `<SPREADSHEET_ID>` 換成你的目標 spreadsheet ID。

```text
請使用 skill，更新 Google Sheet 中有出現的所有縣市，最新一期內政部實價登錄資料，spread id 為 <SPREADSHEET_ID>。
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
請使用 skill，更新 Google Sheet 中有出現的所有縣市，最新一期內政部實價登錄資料，spread id 為 1VeE6YxxSJk3Ltx2-O_TAsbKdfMmUhaIaYMuZbFtY6FI。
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

## 4. 檢查 dry-run 回報

確認 Claude Code/Codex 回報中至少有這幾項：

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

## 5. 確認後才寫入

dry-run 沒問題後，再回覆 Claude Code/Codex：

```text
可寫入資料
```

或：

```text
確認，請寫入 Google Sheet
```

Claude Code/Codex 寫入時應該做：

- 只在 `Data!C:T` 第 2 列插入新資料
- 不插入整列
- 不覆蓋整張 `Data!A:Y`
- 寫入後重設或確認 `Data!A2:B2`、`Data!U2:Y2` 的 ARRAYFORMULA
- 重新讀取 `Data` 和 `Progress` 驗證公式有正常計算

## 6. 寫入後應看到的回報

寫入完成後，Claude Code/Codex 應該回報類似：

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
