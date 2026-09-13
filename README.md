# 內政部實價登錄分縣市 Google Sheet 更新工具

這個 skill 將內政部預售屋實價登錄資料更新到 22 份獨立 Google Spreadsheet。每個縣市有自己的 Spreadsheet，並統一使用 `Data` 分頁。

## 設計重點

- 下載一次內政部 current ZIP，再依縣市處理。
- 從私人 target 設定取得正確的縣市 Spreadsheet ID。
- 每個縣市只讀一次自己的 `Data!A:G` 做雲端去重，不下載完整 A:Y，也不在寫入前重讀。
- 先用「最後一次成功 apply」的 SQLite 水位縮小候選範圍，再以雲端 A:G 作最後去重。
- Google API 遇到 429 會自動指數退避；縣市之間預設 dry-run 等待 2.5 秒、apply 等待 8 秒，避免瞬間耗盡配額。
- 先排除雲端既有資料，再查官方 QueryPrice，減少網路請求。
- dry-run 只讀雲端並產生摘要，不寫入。
- apply 前先檢查所有目標權限、欄名與公式。
- 寫入只操作 `Data!C:T`，保留 `A:B` 與 `U:Y` 公式欄。

## 支援範圍

支援台灣目前 22 個縣市：台北市、台中市、基隆市、台南市、高雄市、新北市、宜蘭縣、桃園市、嘉義市、新竹縣、苗栗縣、南投縣、彰化縣、新竹市、雲林縣、嘉義縣、屏東縣、花蓮縣、台東縣、金門縣、澎湖縣、連江縣。

`臺北市`、`臺中市`、`臺南市`、`臺東縣` 會正規化為設定檔使用的 `台` 字名稱。

## 設定縣市目標

複製 `config.example.json` 為 `city-targets.json`，填入每個縣市的 Spreadsheet ID：

```json
{
  "version": 1,
  "targets": {
    "台北市": {"spreadsheet_id": "...", "sheet": "Data"},
    "新北市": {"spreadsheet_id": "...", "sheet": "Data"}
  }
}
```

`city-targets.json` 已列入 `.gitignore`。不要把憑證、ADC 或 service-account JSON 放進 repository。

每個縣市必須使用不同 Spreadsheet ID；多城市更新不接受一個共用 ID。

同一縣市不要同時執行兩個 apply 工作。批次流程為了避免重複下載 A:G，會信任剛完成的雲端篩選結果；Google Sheets 沒有提供這個流程可用的原子 compare-and-append。

## 安裝依賴與權限

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
python -m pip install -r "$SkillDir\scripts\requirements.txt"
```

若使用 Service Account，將全部目標 Spreadsheet 分享給 service-account email，權限設為 Editor，並在執行時傳入：

```text
--credentials C:\private\lvr-service-account.json
```

若使用 ADC，單純執行 `gcloud auth application-default login` 不包含 Google Sheets scope。請依 [Google API 認證說明](references/google-api-auth.md) 使用 Desktop OAuth client；Google Drive 連接器的登入也不會自動提供給本地 Python。

## 執行 dry-run

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$DataDir = ".\house_price\data"
$TargetsFile = ".\city-targets.json"

python "$SkillDir\scripts\run_batch_update.py" --cities 新竹市 --mode dry-run --data-dir "$DataDir" --targets-file "$TargetsFile"
python "$SkillDir\scripts\run_batch_update.py" --cities 新北市 桃園市 高雄市 --mode dry-run --data-dir "$DataDir" --targets-file "$TargetsFile"
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode dry-run --data-dir "$DataDir" --targets-file "$TargetsFile"
```

請檢查 `house_price/data/processed/batch_update_summary.json`。每個縣市至少要確認：

- Spreadsheet ID 是否正確
- 雲端已存在筆數
- 實際待插入筆數
- `Data!C2:T<end>` 目標範圍
- 公式是否通過驗證
- 建案名稱是否仍有未處理的 `?`
- 主建物佔比補值與空白數量

不要把完整 CSV 或 payload 貼到對話中；本地腳本會處理資料，對話只需讀摘要。

## 增量更新與完整稽核

第一次執行尚未有狀態水位，會掃描 SQLite 內的完整歷史資料；成功 apply 後，水位會逐縣市寫入 `house_price/data/processed/batch_update_state.json`。往後一般執行只轉換新進 SQLite 的紀錄，但仍會讀取雲端 `Data!A:G` 去重。

dry-run、失敗的 apply 與指定 `--trade-month` 都不會推進水位。若曾替換或還原 SQLite，或想定期確認歷史資料，使用：

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode dry-run --full-history --data-dir "$DataDir" --targets-file "$TargetsFile"
```

## 正式寫入

只在 dry-run 經人工確認後執行：

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode apply --data-dir "$DataDir" --targets-file "$TargetsFile"
```

apply 會在任何寫入前預檢全部選定 Spreadsheet。寫入時只在 `Data!C:T` 第 2 列插入儲存格，並重新確認 `Data!A2:B2`、`Data!U2:Y2` 的陣列公式。

Google Sheets 無法讓 22 份 Spreadsheet 形成單一原子交易；若執行中發生網路錯誤，修復後重新執行即可，雲端去重會跳過已成功寫入的交易。

更完整的操作流程見 `references/runbook.md`，欄位與公式定義見 `references/vendor-sheet-schema.md`。
