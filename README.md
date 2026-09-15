# 內政部實價登錄分縣市 Google Sheet 更新 Skill

這個 Skill 會下載內政部最新一期預售屋實價登錄資料，整理進本機 SQLite，再依 target mapping 更新各縣市獨立的 Google Spreadsheet。程式支援台灣全部 22 縣市，每份試算表統一使用 `Data` 分頁。

本文件提供安裝與交給 AI Tool 執行的完整流程。正式寫入前預設先跑 dry-run；憑證必須留在使用者本機。Spreadsheet ID 可使用 repository 內刻意公開的 mapping，或由使用者建立不提交 Git 的私人 mapping。

## 功能摘要

- 一次下載內政部 current ZIP，再依 target mapping 中選定的縣市處理。
- 將正規化資料保存於本機 SQLite，後續可做增量更新。
- 每個縣市只讀自己的 `Data!A:G` 做雲端去重：D/F/G 相同且 C 或 E 至少一項相同，即視為既有交易。
- 只對雲端尚未存在的資料查詢官方 QueryPrice 詳細欄位，降低執行時間與請求量。
- 建案名稱含無法辨識字元 `?` 時，AI 會先依可驗證網路來源研究、更新別名表，再重跑；無法唯一判定時停止，不猜測。
- dry-run 不修改 Google Sheet，也不推進增量水位。
- apply 前會預檢全部目標的權限、欄位與公式。
- 正式寫入只操作 `Data!C:T`；`A:B` 與 `U:Y` 公式欄會保留並重新驗證。
- Google API 遇到 429 會自動指數退避；可安全重試的讀取與更新也會重試 timeout 和暫時性 5xx，縣市間另有節流等待。
- 成功 apply 後逐縣市保存水位，失敗縣市可安全重跑。

## 支援縣市

台北市、台中市、基隆市、台南市、高雄市、新北市、宜蘭縣、桃園市、嘉義市、新竹縣、苗栗縣、南投縣、彰化縣、新竹市、雲林縣、嘉義縣、屏東縣、花蓮縣、台東縣、金門縣、澎湖縣、連江縣。

程式會將 `臺北市`、`臺中市`、`臺南市`、`臺東縣` 正規化為設定檔採用的「台」字名稱。

## 新使用者安裝

### 1. 下載 repository

```bash
git clone https://github.com/Feng0803/creator-price-skill.git
cd creator-price-skill
```

### 2. 讓 AI Tool 找得到 Skill

不同 AI Tool 的 Skill 安裝方式可能不同。核心原則是：讓 AI 能讀取 repository 根目錄的 `SKILL.md`，並在提示詞中提供它的絕對路徑。

Codex 可建立符號連結：

```bash
mkdir -p ~/.codex/skills
ln -s "<REPO_DIR>" ~/.codex/skills/lvr-land-vendor-sheet
```

完成後重新開啟工作階段，並在提示詞中指定 `$lvr-land-vendor-sheet`。若使用其他支援本機 Skill 的 AI Tool，請把整個 repository 安裝到該工具的 skills 目錄；若工具不支援自動發現，就直接附上 `<REPO_DIR>/SKILL.md` 的路徑。

### 3. 安裝 Python 依賴

建議使用 Python 3.10 以上與獨立虛擬環境。

Linux / macOS：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r scripts/requirements.txt
```

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\scripts\requirements.txt
```

### 4. 準備 Google Spreadsheet mapping

此 Skill 會更新既有試算表，不會自動建立新模板。程式支援完整 22 縣市；目前 repository 另附 `city-targets-top10.json`，其中是已公開的 21 份既有目標，不含連江縣。使用這份 mapping 時應選擇 `--cities configured`。

不論使用公開或私人 mapping，每個縣市都必須：

- 使用不同的 Spreadsheet ID。
- 有一個名稱完全相同的 `Data` 分頁。
- 欄位與公式符合 [vendor-sheet-schema.md](references/vendor-sheet-schema.md)。
- 將試算表分享給 Service Account email，權限設為 Editor。

若要使用自己的目標，複製範例設定並填入需要的 Spreadsheet ID：

```bash
cp config.example.json city-targets.json
```

Windows PowerShell：

```powershell
Copy-Item .\config.example.json .\city-targets.json
```

格式如下：

```json
{
  "version": 1,
  "targets": {
    "台北市": {"spreadsheet_id": "台北市試算表ID", "sheet": "Data"},
    "新北市": {"spreadsheet_id": "新北市試算表ID", "sheet": "Data"}
  }
}
```

`city-targets.json` 已列入 `.gitignore`。多縣市執行不接受共用 Spreadsheet ID。repository 內的 `city-targets-top10.json` 則是刻意公開並追蹤的共用 routing，不應放入任何憑證。

mapping 只包含部分縣市時使用 `--cities configured`，程式會依 mapping 順序更新其中已設定的城市；`--cities all` 仍代表完整 22 縣市。

### 5. 設定 Google 認證

1. 在 Google Cloud 專案啟用 Google Sheets API。
2. 建立 Service Account 並下載 JSON 金鑰。
3. 把 mapping 內所有目標 Spreadsheet 分享給該 Service Account 的 `client_email`。
4. 將金鑰保存在 repository 外的私人路徑，例如 `~/.config/lvr/service-account.json`。
5. 執行時透過 `--credentials` 傳入路徑。

不要把 Service Account JSON、private key、私人 `city-targets.json` 或 ADC 檔案貼進提示詞、README、issue 或 commit。只需要告訴 AI 憑證檔案的本機路徑。

若改用 ADC，`gcloud auth application-default login` 預設不一定含 Google Sheets scope；請依 [Google API 認證說明](references/google-api-auth.md) 設定 Desktop OAuth client。Google Drive 連接器的登入也不會自動提供給本機 Python。

## 交給 AI Tool 前要提供的資訊

先準備以下四個絕對路徑：

- `<SKILL_DIR>`：本 repository。
- `<DATA_DIR>`：存放下載資料、SQLite、cache、摘要與增量狀態的目錄。
- `<TARGETS_FILE>`：公開的 `city-targets-top10.json`，或使用者自己的私人 `city-targets.json`。
- `<SERVICE_ACCOUNT_JSON_PATH>`：repository 外的 Service Account JSON。

AI 只需要路徑，不需要看到或回傳金鑰內容。

## 推薦的完整更新 Prompt

### 單一 Prompt：dry-run 通過後直接 apply

若是可信任且可長時間執行的 AI agent，也可使用一個提示詞完成；這段文字已包含正式寫入授權：

```text
請使用 $lvr-land-vendor-sheet（SKILL.md：<SKILL_DIR>/SKILL.md），以 <DATA_DIR>、<TARGETS_FILE> 與 <SERVICE_ACCOUNT_JSON_PATH> 抓取內政部最新一期預售屋資料，使用 --cities configured 更新 mapping 內已設定的全部獨立 Google Spreadsheet。

先執行完整 dry-run，包含本機 SQLite 正規化、增量候選、雲端 Data!A:G 去重、QueryPrice 補值、公式驗證與建案名稱檢查。去重時 D 棟及號、F 交易日期、G 總價必須相同，且 C 地址或 E 建案名稱至少一項相同；同批候選也使用這個規則。若名稱含「?」或編碼損壞，請依 SKILL.md 自動進行有來源證據的網路研究、更新 references/project-name-aliases.json，並重跑受影響縣市；無法唯一判定時停止，不可猜測。

我明確授權：只有在 mapping 內所有縣市的 dry-run 全部通過、目標與公式皆正確、沒有未解決名稱，且沒有阻斷性異常時，才直接執行 apply，不必再次詢問。任一阻斷檢查失敗就停止，不得部分寫入。

apply 時只寫 Data!C:T，保留並驗證 A:B 與 U:Y；以雲端 A:G 去重，成功縣市才推進增量水位。不要顯示、複製或提交任何憑證內容，也不要把完整 CSV 或 payload 貼到對話。

最後以 mapping 內所有縣市的表格摘要 dry-run 預計新增、apply 實際新增、精確匹配、混合規則匹配、跳過、公式狀態、錯誤與警告，並回報總新增筆數及失敗縣市。
```

注意：Google Sheets 無法讓多份不同 Spreadsheet 形成單一原子交易。即使提示詞要求「阻斷時不部分寫入」，這只能保證寫入前的全體預檢；若 apply 執行到一半才發生網路或 API 錯誤，部分縣市可能已成功。修復後直接重跑即可，雲端去重會跳過已寫入交易。

## 增量更新與本機同步

第一次執行沒有狀態水位，會掃描 SQLite 內的完整歷史資料。成功 apply 後，水位逐縣市寫入：

```text
<DATA_DIR>/processed/batch_update_state.json
```

往後一般執行只轉換新進 SQLite 的紀錄，但仍會以各縣市雲端 `Data!A:G` 做最終去重。dry-run、失敗的 apply 與指定 `--trade-month` 都不會推進水位。

本機 SQLite 會隨下載與正規化流程更新；Google Sheet 是正式輸出端。若曾替換、還原或懷疑 SQLite 狀態不完整，先用 `--full-history` dry-run 稽核。

批次摘要預設位於：

```text
<DATA_DIR>/processed/batch_update_summary.json
```

## 執行後至少檢查

- mapping 內所有 Spreadsheet ID 是否正確且互不重複。
- 雲端已存在與實際待新增筆數是否合理。
- 寫入目標是否為各自的 `Data!C2:T<end>`。
- `Data!A:B`、`Data!U:Y` 公式是否通過。
- 是否還有未處理的 `?` 建案名稱。
- 主建物佔比補值與空白數量。
- 是否有 403、429、網路錯誤或個別縣市失敗。

不要把完整 CSV 或寫入 payload 貼到 AI 對話；讓本機腳本處理資料，AI 只需閱讀摘要。

## 安全與維運注意事項

- 不要將憑證或私人 `city-targets.json` commit 到 Git。
- 若金鑰曾貼到聊天、issue、log 或 commit，請立刻在 Google Cloud 撤銷並建立新金鑰。
- 同一縣市不要同時執行兩個 apply。Google Sheets 不提供本流程可用的原子 compare-and-append。
- 預設縣市間等待為 dry-run 2.5 秒、apply 8 秒；除非確認配額充足，不建議移除。
- Google API 429 會依指數退避重試；可安全重試的操作也會重試 timeout 與暫時性 5xx，執行中斷後可安全重跑。
- 定期排程建議固定使用同一個 `DATA_DIR`，才能保留 SQLite、cache 與增量水位。
- 自動排程正式 apply 前，先在相同環境完成至少一次人工 dry-run 與 apply 驗證。

更完整的操作流程見 [runbook.md](references/runbook.md)，欄位與公式定義見 [vendor-sheet-schema.md](references/vendor-sheet-schema.md)，認證設定見 [google-api-auth.md](references/google-api-auth.md)。
