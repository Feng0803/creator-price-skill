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

## 2. 先完成 ADC 設定

這個 skill 在 `apply` 寫入 Google Sheet 前，會使用 Google Sheets API。建議先在本機完成 Application Default Credentials（ADC）設定，之後 Codex 才能安全地讀取目標試算表、做雲端去重，並在你確認後寫入。

### 2.1 安裝或確認 Google Cloud CLI

先確認本機可以執行 `gcloud`：

```powershell
gcloud --version
```

如果找不到 `gcloud`，請先安裝 Google Cloud CLI：

```text
https://cloud.google.com/sdk/docs/install
```

安裝完成後，重新開啟 PowerShell，再執行一次：

```powershell
gcloud --version
```

### 2.2 登入 ADC

在 PowerShell 執行：

```powershell
gcloud auth application-default login
```

執行後會開啟瀏覽器，請用有權限存取目標 Google Sheet 的 Google 帳號登入並授權。

如果你的終端環境無法開瀏覽器，可以改用：

```powershell
gcloud auth application-default login --no-launch-browser
```

### 2.3 用 skill 內建工具檢查 ADC

回到這個專案根目錄，設定 skill 路徑和 spreadsheet ID：

```powershell
$SkillDir = ".\skill_creator\lvr-land-vendor-sheet"
$SpreadsheetId = "<SPREADSHEET_ID>"
```

檢查 ADC 是否能讀取目標 Google Sheet：

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --spreadsheet-id "$SpreadsheetId"
```

也可以用另一個檢查工具確認：

```powershell
python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id "$SpreadsheetId"
```

成功時，輸出應該會顯示 `ok: true`、試算表標題，以及可讀到的 sheet 名稱。這些工具不應該印出 token、private key 或 credential JSON 內容。

### 2.4 如果檢查失敗

常見原因：

- 登入的 Google 帳號沒有目標 Google Sheet 權限。
- spreadsheet ID 貼錯。
- 尚未安裝 Google API Python 套件。
- `gcloud` 安裝後尚未重新開啟 PowerShell。

可以先安裝 Python 依賴：

```powershell
pip install -r "$SkillDir\scripts\requirements.txt"
```

再重新登入 ADC：

```powershell
gcloud auth application-default login
```

如果使用 service account，不需要 ADC，但必須把目標 Google Sheet 分享給 service account email，並在執行 apply 時提供：

```powershell
--credentials C:\safe\path\service-account.json
```

credential JSON 請放在 repo 外，不要提交到 git。

## 3. 先執行 dry-run，不要寫入

把下面 prompt 貼給 Claude Code/Codex，記得把 `<SPREADSHEET_ID>` 換成你的目標 spreadsheet ID。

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
