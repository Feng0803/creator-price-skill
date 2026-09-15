# Plan: Local Google API Write Workflow

## Goal

Move live Google Sheet writes out of connector payloads and into local Python scripts that call the Google Sheets API directly.

The skill should let Codex run city updates with small summary outputs only. Large row payloads must stay in local files and API calls, not in the conversation.

## Why This Change

The current connector-based fallback can upload data, but it is token-expensive because each `batchUpdate` payload is emitted through the chat tool call. This does not scale to multiple cities.

The target workflow is:

```text
natural language request
  -> Codex runs one local command
  -> local script fetches/transforms/dedupes/uploads
  -> Codex reads small summary JSON
  -> Codex reports only counts, target ranges, and warnings
```

## Desired User Experience

Supported natural-language requests:

```text
使用 skill dry-run 新竹市
使用 skill 上傳新竹市
使用 skill dry-run 新北市、桃園市、高雄市
使用 skill 上傳新北市、桃園市、高雄市
使用 skill dry-run 全部縣市
使用 skill 上傳全部縣市
```

Corresponding script calls:

```powershell
python scripts/run_batch_update.py --cities 新竹市 --mode dry-run
python scripts/run_batch_update.py --cities 新竹市 --mode apply
python scripts/run_batch_update.py --cities 新北市 桃園市 高雄市 --mode dry-run
python scripts/run_batch_update.py --cities all --mode apply
```

## Supported City Mapping

Historical planning example below; current canonical city codes and `Data` sheet routing are defined in `scripts/city_config.py`, and the bundled 21-city Spreadsheet targets are in `city-targets-top10.json`.

```json
{
  "台北市": { "city_code": "A", "sheet": "Data" },
  "新北市": { "city_code": "F", "sheet": "新北市" },
  "桃園市": { "city_code": "H", "sheet": "桃園市" },
  "新竹市": { "city_code": "O", "sheet": "新竹市" },
  "新竹縣": { "city_code": "J", "sheet": "新竹縣" },
  "台中市": { "city_code": "B", "sheet": "台中市" },
  "台南市": { "city_code": "D", "sheet": "台南市" },
  "高雄市": { "city_code": "E", "sheet": "高雄市" }
}
```

## Authentication Plan

Support two local Google API authentication modes.

### Option A: Application Default Credentials

Use this for a single developer machine.

```powershell
gcloud auth application-default login
```

Then run:

```powershell
python scripts/check_google_auth.py --spreadsheet-id <SPREADSHEET_ID>
```

### Option B: Service Account

Use this for repeatable automation.

1. Create a Google Cloud service account.
2. Enable Google Sheets API for the project.
3. Download the service-account JSON outside the repo.
4. Share the target Google Sheet with the service-account email.
5. Run with either:

```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS="C:\safe\path\service-account.json"
python scripts/check_google_auth.py --spreadsheet-id <SPREADSHEET_ID>
```

or:

```powershell
python scripts/run_batch_update.py --cities 新竹市 --mode dry-run --credentials C:\safe\path\service-account.json
```

Do not commit credential files.

## Files To Add

### `scripts/check_google_auth.py`

Purpose:

- Verify Google API packages are installed.
- Verify ADC or service-account credentials can authenticate.
- Verify the target spreadsheet can be read.
- Print only a compact JSON summary.

Example output:

```json
{
  "ok": true,
  "spreadsheet_id": "redacted-or-user-provided",
  "title": "skill測試",
  "sheets": ["Data", "新北市", "桃園市", "新竹市"]
}
```

### `scripts/setup_google_adc.py`

Purpose:

- Check whether Google Cloud CLI is installed.
- Optionally run `gcloud auth application-default login`.
- Support `--no-launch-browser` for remote/headless terminals.
- Verify ADC can read the target spreadsheet after login.
- Print only compact status JSON.

Example commands:

```powershell
python scripts/setup_google_adc.py --spreadsheet-id <SPREADSHEET_ID>
python scripts/setup_google_adc.py --login --spreadsheet-id <SPREADSHEET_ID>
python scripts/setup_google_adc.py --login --no-launch-browser --spreadsheet-id <SPREADSHEET_ID>
```

The script must not print token files or credential contents.

### `scripts/city_config.py`

Purpose:

- Store supported city mapping once.
- Normalize aliases like `全部縣市`, `all`, and city lists.
- Prevent typo-prone city-code logic from being repeated across scripts.

### `scripts/run_batch_update.py`

Purpose:

- Be the main entrypoint for both single-city and multi-city updates.
- Run shared source-data refresh once per batch.
- Run city-specific export/detail-ratio/update steps for each requested city.
- Write one summary JSON per city and one batch summary JSON.
- Never print full row payloads.

Required arguments:

```text
--cities <city...|all>
--mode dry-run|apply
--data-dir <path>
--spreadsheet-id <id>
--workbook <path>
--credentials <optional path>
```

Recommended defaults:

```text
--data-dir house_price/data
--spreadsheet-id from LVR_VENDOR_SPREADSHEET_ID
--workbook from LVR_VENDOR_WORKBOOK or <data-dir>/vendor.xlsx
```

### `references/google-api-auth.md`

Purpose:

- Explain ADC and service account setup.
- Explain how to share the Sheet with a service account.
- Explain which files must stay outside git.
- Keep detailed auth docs out of `SKILL.md`.

## Files To Modify

### `SKILL.md`

Add a short "Local Google API Write Mode" section:

```md
Use local Google Sheets API scripts for live writes. Do not emit row payloads into chat or use connector batch payloads for normal updates.

For updates, prefer:

python scripts/run_batch_update.py --cities <city...|all> --mode dry-run
python scripts/run_batch_update.py --cities <city...|all> --mode apply

Read only `processed/batch_update_summary.json` and city summary JSON files before responding.
Use the Google Drive connector only when local Google API credentials are unavailable and the payload is small.
```

Also add `references/google-api-auth.md` to the references list, but instruct Codex to read it only when auth setup fails or the user asks about setup.

### `scripts/update_google_sheet.py`

Keep this script as the low-level Google Sheets writer, but make sure it supports:

- Dry-run summary without requiring credentials.
- Apply mode with ADC or `--credentials`.
- Cloud dedupe before write.
- Top insertion using only `<TargetSheet>!C:T`.
- Formula anchor reset after insertion.
- Readback verification.
- Compact JSON report written to disk.

Add or verify these output fields:

```json
{
  "mode": "apply",
  "city_name": "新竹市",
  "target_sheet": "新竹市",
  "local_new_rows": 83,
  "already_exists_in_cloud": 0,
  "rows_to_insert": 83,
  "inserted_rows": 83,
  "target_range": "新竹市!C2:T84",
  "formula_verified": true,
  "main_building_ratio_filled": 81,
  "main_building_ratio_blank": 2
}
```

### `scripts/requirements.txt`

Keep these dependencies:

```text
google-api-python-client>=2.0.0
google-auth>=2.0.0
google-auth-oauthlib>=1.0.0
cryptography>=41.0.0
openpyxl>=3.1.0
requests>=2.31.0
```

### `.gitignore`

Keep or add:

```gitignore
config.local.json
.env
*.credentials.json
*service-account*.json
application_default_credentials.json
house_price/data/
data/
**/__pycache__/
*.pyc
```

## Batch Workflow

### Dry Run

1. Validate arguments.
2. Resolve city list.
3. Check source workbook and target spreadsheet ID.
4. Download or refresh official LVR data once.
5. For each city:
   1. Export vendor rows.
   2. Fetch official QueryPrice detail ratios.
   3. Run Google Sheet updater in dry-run mode.
   4. Write `<data-dir>/processed/<city>_update_summary.json`.
6. Write `<data-dir>/processed/batch_update_summary.json`.
7. Print only the batch summary.

### Apply

1. Require explicit user confirmation before Codex runs apply.
2. Verify credentials before fetching or writing:
   1. If `--credentials` is provided, pass it through to `update_google_sheet.py`.
   2. Otherwise run `scripts/setup_google_adc.py --spreadsheet-id <SPREADSHEET_ID>`.
   3. If ADC is not ready, stop and instruct the user to run `setup_google_adc.py --login`.
3. Resolve city list.
4. Optionally rerun dry-run if summaries are stale.
5. For each city:
   1. Re-read cloud keys.
   2. Deduplicate against cloud.
   3. Insert cells only in `<TargetSheet>!C:T` at row 2.
   4. Write values to `<TargetSheet>!C2:T<n>`.
   5. Reset formula anchors in `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2`.
   6. Read back first inserted row, last inserted row, and formula cells.
   7. Write city apply summary.
6. Write batch apply summary.
7. Print only compact results.

## Summary-Only Output Contract

Codex should read and report only these files:

```text
<data-dir>/processed/batch_update_summary.json
<data-dir>/processed/<city>_update_summary.json
<data-dir>/processed/detail_cache/detail_ratio_report.json
```

Codex should not read or paste:

```text
google_sheet_payload.json
vendor_data_new_rows_with_detail_ratio.csv
large batchUpdate request JSON
full Google Sheet cell dumps
```

## Safety Requirements

- Do not write data into formula columns `A:B` or `U:Y`.
- Do not insert whole rows above row 2.
- Insert cells only in target `C:T`.
- Reset formula anchors after top insertion.
- Use official QueryPrice `bs` for main-building ratio; leave blank when unmatched.
- Keep credential files outside the repo.
- Treat connector upload as fallback only, not normal workflow.
- Require explicit user confirmation before apply unless the user's latest instruction is clearly "上傳" or "apply".

## Testing Plan

### Phase 1: Auth

```powershell
python scripts/check_google_auth.py --spreadsheet-id <SPREADSHEET_ID>
```

Expected:

- Auth succeeds.
- Spreadsheet metadata can be read.
- No credential file content is printed.

### Phase 2: Single-City Dry Run

```powershell
python scripts/run_batch_update.py --cities 新竹市 --mode dry-run --spreadsheet-id <SPREADSHEET_ID>
```

Expected:

- Summary JSON exists.
- No live write happens.
- No full payload is printed.

### Phase 3: Single-City Apply

Use a test spreadsheet or a copy first.

```powershell
python scripts/run_batch_update.py --cities 新竹市 --mode apply --spreadsheet-id <TEST_SPREADSHEET_ID>
```

Expected:

- New rows are inserted only in `新竹市!C:T`.
- Formula columns expand correctly.
- Apply summary reports inserted rows and formula verification.

### Phase 4: Multi-City Dry Run

```powershell
python scripts/run_batch_update.py --cities 新北市 桃園市 高雄市 --mode dry-run --spreadsheet-id <SPREADSHEET_ID>
```

Expected:

- Source ZIP is fetched once.
- Each city gets its own summary.
- Batch summary totals match city summaries.

### Phase 5: All-City Apply

Use only after single-city and multi-city dry-runs are stable.

```powershell
python scripts/run_batch_update.py --cities all --mode apply --spreadsheet-id <SPREADSHEET_ID>
```

Expected:

- All supported cities are processed.
- Failures are isolated by city.
- Final batch summary lists inserted, skipped, and failed city counts.

## Suggested Implementation Order

1. Add `scripts/city_config.py`.
2. Add `scripts/check_google_auth.py`.
3. Add `scripts/setup_google_adc.py`.
4. Enhance `scripts/update_google_sheet.py` summary output and readback verification.
5. Add `scripts/run_batch_update.py`.
6. Add `references/google-api-auth.md`.
7. Update `SKILL.md` to prefer local API scripts.
8. Run `py_compile` on all scripts.
9. Run auth check.
10. Run single-city dry-run.
11. Run single-city apply against a copied spreadsheet.
12. Run multi-city dry-run.

## Acceptance Criteria

- A user can say "使用 skill dry-run 新竹市" and Codex runs one local command.
- A user can say "使用 skill 上傳新北市、桃園市、高雄市" and Codex runs one local command after confirmation.
- No Google Sheets row payload is emitted into the conversation during normal operation.
- The skill can update multiple cities without connector token blowup.
- Secret files remain outside git and are ignored if accidentally placed in the repo.
