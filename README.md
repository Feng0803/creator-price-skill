# 內政部實價登錄分縣市 Google Sheet 更新 Skill

這個 Skill 會抓取內政部最新一期預售屋資料，整理進本機 SQLite，再更新各縣市獨立的 Google Spreadsheet。程式支援 22 縣市；此 repository 內建 21 份 Google Sheet 的 city mapping（不含連江縣），每份使用 `Data` 分頁。

`city-targets-top10.json` 和 `references/project-name-aliases.json` 都隨 repository 提供，不必再填建案或縣市 mapping。新使用者仍須自行準備有權限的 Google 憑證；公開的 Spreadsheet ID 不會授予編輯權限。腳本預設模式是 dry-run；單一 Prompt 會先驗證全部目標，再依其中的明確授權 apply。

## 功能摘要

- 一次下載內政部 current ZIP，再依 target mapping 中選定的縣市處理。
- 將正規化資料保存於本機 SQLite，後續可做增量更新。
- 每個縣市唯讀自己的 `Data!A:G`，取其中 C:G 去重：D/F/G 相同且 C 或 E 至少一項相同，即視為既有交易。
- 只對雲端尚未存在的資料查詢官方 QueryPrice 詳細欄位，降低執行時間與請求量。
- 建案別名預設從內建 JSON 載入；新出現的無法辨識字元 `?` 由 AI 依可驗證網路來源研究、補入別名表並重跑；無法唯一判定時停止，不猜測。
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

### 3. Python 環境

建議使用 Python 3.10 以上與獨立虛擬環境。可先自行安裝下列依賴；單一 Prompt 也會要求 AI 在缺少依賴時於 repository 內建立 `.venv` 並安裝。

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

### 4. 內建 city mapping 與建案 mapping

- `city-targets-top10.json` 已設定 21 份獨立試算表，沒有連江縣；`--cities configured` 無須再提供 `--targets-file`，會依此檔案順序處理 21 縣市。指定單一已設定縣市時也可直接使用內建目標。
- `references/project-name-aliases.json` 已包含既有建案別名，程式預設自動載入；若最新資料又有無法辨識名稱，單一 Prompt 會要求 AI 依來源證據補入並重跑。
- 此 Skill 只更新既有試算表，不建立模板。每份目標須有符合 [欄位與公式規格](references/vendor-sheet-schema.md) 的 `Data` 分頁，且使用者的 Service Account 必須對全部選定目標有 Editor 權限。內建 ID 是 routing，不是存取權限。

若要改用自己的試算表，可自行建立私人 `city-targets.json`，僅列出要更新的縣市並以 `--targets-file` 指定；此檔已列入 `.gitignore`，不得放入憑證。格式例如：

```json
{
  "version": 1,
  "targets": {
    "台北市": {"spreadsheet_id": "台北市試算表ID", "sheet": "Data"},
    "新北市": {"spreadsheet_id": "新北市試算表ID", "sheet": "Data"}
  }
}
```

私人 mapping 中每個城市需有不同的 Spreadsheet ID；部分縣市用 `--cities configured`，完整 22 縣市才用 `--cities all`。不可從其他城市推測連江縣的目標。

### 5. 設定 Google 認證

1. 在 Google Cloud 專案啟用 Google Sheets API。
2. 建立 Service Account 並下載 JSON 金鑰。
3. 把 mapping 內所有目標 Spreadsheet 分享給該 Service Account 的 `client_email`。
4. 將金鑰保存在 repository 外的私人路徑，例如 `~/.config/lvr/service-account.json`。
5. 執行時透過 `--credentials` 傳入路徑。

不要把 Service Account JSON、private key、私人 `city-targets.json` 或 ADC 檔案貼進提示詞、README、issue 或 commit。只需要告訴 AI 憑證檔案的本機路徑。

若改用 ADC，`gcloud auth application-default login` 預設不一定含 Google Sheets scope；請依 [Google API 認證說明](references/google-api-auth.md) 設定 Desktop OAuth client。Google Drive 連接器的登入也不會自動提供給本機 Python。

## 交給 AI Tool 前要提供的資訊

先把這個 repository 安裝成 AI Tool 可讀的 `lvr-land-vendor-sheet`，再準備一個必填資訊：Service Account JSON 的本機絕對路徑。不要貼憑證內容。若使用其他 AI Tool，須能讀取 `SKILL.md`、執行本機 Python、存取官方與 Google API，並在需要研究新建案別名時具備網路搜尋能力。

Prompt 會從 SKILL 所在 repository 自動使用內建兩份 mapping，並以 `<SKILL_DIR>/house_price/data` 作為固定資料目錄；可在 Prompt 中改指定另一個持久化資料目錄。需要更新 22 縣市或自己的試算表時，另給私人 mapping 的絕對路徑，不要直接修改內建公開 mapping。

## 推薦的完整更新 Prompt

把下方的 `<SERVICE_ACCOUNT_JSON_PATH>` 換成你自己的憑證檔案絕對路徑。這個單一 Prompt 已明確授權 dry-run 通過後 apply；若有阻斷異常則不授權開始寫入。

```text
請使用 $lvr-land-vendor-sheet（此 repository 的 SKILL.md）更新內建 city-targets-top10.json 設定的全部 21 份獨立 Google Spreadsheet；建案別名使用內建 references/project-name-aliases.json。我的 Service Account JSON 路徑是 <SERVICE_ACCOUNT_JSON_PATH>，只讀取檔案做認證，不要顯示或複製內容。以 SKILL.md 所在 repository 的 house_price/data 為固定 DATA_DIR；若缺少 Python 依賴，先在 repository 內建立 .venv 並安裝 scripts/requirements.txt。

先用 --cities configured 完成全部 21 縣市 dry-run：下載內政部最新一期預售屋 current ZIP、更新本機 SQLite、產生增量候選、唯讀各雲端 Data!A:G 表頭和交易資料，取其中 C:G 依「D 棟及號、F 交易日期、G 總價相同，且 C 建物坐落或 E 建案名稱相同」去重，同批候選也用同一規則。只對雲端新資料進行官方 QueryPrice 補值，並驗證目標、必填欄位、公式與建案名稱。不要貼完整 CSV、雲端資料或 payload。

若出現「?」或編碼損壞的建案名稱，依 SKILL.md 進行有來源證據的網路研究，把可唯一確認的名稱補入內建別名 JSON；先重跑受影響縣市，再重跑完整 21 縣市 dry-run。無法唯一判定時停止，不得猜測或使用 --allow-unknown-project-names。

我明確授權：只有在同一份 city mapping、建案別名與 DATA_DIR 的 21 縣市 dry-run 全部通過，沒有未解決名稱、目標／公式錯誤或其他阻斷異常時，才直接 apply，不必再次詢問。apply 必須使用 --cities configured --skip-fetch，沿用剛驗證過的 SQLite 官方來源，不可重新下載 current ZIP；開始寫入前重新預檢全部目標，並以最新雲端資料再次去重。預檢失敗不得開始寫入。

apply 只寫 Data!C:T，保留並驗證 A:B 和 U:Y；成功縣市才推進增量水位。若寫入期間發生 API、網路或個別縣市錯誤，立即停止後續寫入，清楚回報已成功及失敗縣市；不得聲稱跨試算表寫入具原子性。

最後以 21 縣市表格摘要 dry-run 預計新增、apply 實際新增、精確匹配、混合規則匹配、跳過、公式狀態、錯誤與警告，並回報總新增筆數。
```

Google Sheets 無法讓 21 份不同 Spreadsheet 形成單一原子交易。上面的授權能保證寫入前的全體預檢，但執行期錯誤仍可能發生在部分縣市已成功之後；修復後重跑會以雲端去重跳過已寫入交易。此 Skill 會更新本機 SQLite 和 Google Sheets，不包含 LINE Bot SSD SQLite 快取重新同步。

## 增量更新與本機同步

第一次執行沒有狀態水位，會掃描 SQLite 內的完整歷史資料。成功 apply 後，水位逐縣市寫入：

```text
<DATA_DIR>/processed/batch_update_state.json
```

往後一般執行只轉換新進 SQLite 的紀錄，但仍會唯讀各縣市雲端 `Data!A:G`，使用其中 C:G 做最終去重。dry-run、失敗的 apply 與指定 `--trade-month` 都不會推進水位。

本機 SQLite 會隨下載與正規化流程更新；Google Sheet 是正式輸出端。若曾替換、還原或懷疑 SQLite 狀態不完整，先用 `--full-history` dry-run 稽核。

批次摘要預設位於：

```text
<DATA_DIR>/processed/batch_update_summary.json
```

## 執行後至少檢查

- 內建或自訂 mapping 中所有 Spreadsheet ID 是否正確且互不重複，Service Account 是否有權限。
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
