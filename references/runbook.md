# Runbook

## Dry Run

From the repository root that owns the local data folder, set the skill path, data path, target spreadsheet, and vendor workbook:

```powershell
$SkillDir = "$env:USERPROFILE\.codex\skills\lvr-land-vendor-sheet"
$DataDir = ".\house_price\data"
$SpreadsheetId = "<YOUR_GOOGLE_SHEET_ID>"
$VendorWorkbook = "$DataDir\vendor.xlsx"
$CityCode = "A"
$CityName = "台北市"
$TargetSheet = "Data"

python "$SkillDir\scripts\fetch_lvr_land.py" --data-dir "$DataDir" current
python "$SkillDir\scripts\export_vendor_data.py" --data-dir "$DataDir" --workbook "$VendorWorkbook" --sheet "$TargetSheet" --city-code "$CityCode"
python "$SkillDir\scripts\fetch_lvr_details.py" --data-dir "$DataDir" --overwrite
python "$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId" --target-sheet "$TargetSheet" --city-name "$CityName"
```

`fetch_lvr_details.py` reuses `detail_cache/query_price_cache.json`, but it must refresh any cached district/month group whose latest official `e` date is older than the latest source `交易日期` in the current CSV. Check `detail_ratio_report.json` for `cache_statuses`, `source_max_dates`, and `api_max_dates`; a current-batch run may legitimately show `stale_date_range` groups when the month has received newly released transactions.

Expected local outputs:

```text
<data-dir>/raw/<batch>.zip
<data-dir>/raw/<batch>/
<data-dir>/lvr_land.sqlite3
<data-dir>/processed/<batch>_new.csv
<data-dir>/processed/vendor_data_merged.csv
<data-dir>/processed/vendor_data_new_rows.csv
<data-dir>/processed/vendor_data_new_rows_with_detail_ratio.csv
<data-dir>/processed/vendor_update_report.json
<data-dir>/processed/detail_cache/detail_ratio_report.json
<data-dir>/processed/vendor_workbook_sync_summary.json
<data-dir>/workbook_backups/vendor_<timestamp>.xlsx
```

## Live Google Sheet Update

Do not perform a live write until the dry-run summary has been reviewed.

Use the bundled authenticated updater or the Google Sheets connector to:

1. Read spreadsheet metadata.
2. Confirm `<TargetSheet>` exists and has 25 columns.
3. Read `<TargetSheet>!A1:Y2` to verify formula cells.
4. Read existing `<TargetSheet>!C:T` rows or a bounded range covering populated rows.
5. Build business keys for existing rows.
6. Compare cloud keys with `vendor_data_new_rows_with_detail_ratio.csv`.
7. Report the cloud-dedupe summary and wait for explicit user confirmation:

```text
Local new rows: <N>
Already exists in cloud: <X>
Rows to insert: <N-X>
Insert position: top
Target range: <TargetSheet>!C2:T<end>
```

8. Insert only `<TargetSheet>!C:T` cells at row 2 and write only confirmed new rows into `<TargetSheet>!C2:T<n>`.
9. Re-read `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2`. If any formula range was shifted away from row 2, reset the formula anchors before continuing.
10. Re-read inserted rows and formula output columns.
11. Re-read `Progress!A2:Z5`.
12. Re-read one vendor tab such as `創意家!A1:AA10`.
13. When every requested city succeeds, export the complete cloud workbook with `scripts/sync_vendor_workbook.py`, validate it, preserve the current local workbook in `workbook_backups`, and install the cloud snapshot as `vendor.xlsx`. Do not replace the local file after a partial or ambiguous apply failure.

Google Sheets API apply command:

```powershell
python "$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId" --target-sheet "$TargetSheet" --city-name "$CityName" --apply
```

`--insert-position top` is the default. It inserts cells only in `<TargetSheet>!C:T`, not entire rows. Apply mode then resets the array formula anchors in `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2` so their references still start at row 2. Successful batch apply runs synchronize the local workbook by default; pass `--no-sync-local-after-apply` only for an explicitly cloud-only operation.

Standalone synchronization after a manually recovered apply:

```powershell
python "$SkillDir\scripts\sync_vendor_workbook.py" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook" --credentials "<SERVICE_ACCOUNT_JSON>"
```

Authentication options:

- Default: Google Application Default Credentials.
- Service account: add `--credentials path\to\service-account.json`, and share the spreadsheet with that service-account email.

Keep credentials outside the skill folder and outside the repository. Do not commit ADC files, service-account JSON, `.env`, or local config files.

Python package requirements for `--apply`:

```powershell
pip install -r "$SkillDir\scripts\requirements.txt"
```

If these packages or credentials are unavailable, use Codex's Google Sheets connector with `<data-dir>\processed\google_sheet_payload.json` after reviewing the dry-run report.

## Write Safety Checklist

- Target range must be `<TargetSheet>!C<start>:T<end>`.
- For top insertion, start row must be `2`.
- Insert cells in `C:T` only; never insert full rows above row 2.
- Never write data values into `<TargetSheet>!A:B`.
- Never write data values into `<TargetSheet>!U:Y`.
- After top insertion, formulas in `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2` must reference row 2 ranges, for example `E2:E`, not shifted ranges such as `E83:E`.
- Never write `Progress`.
- Preserve number/date formats where possible.
- Use dry-run for row count, target range, min/max trade month, and top project names.
- Replace `vendor.xlsx` only after the exported cloud XLSX passes sheet, header, `Progress` formula, and nondecreasing-row validation; retain the previous file under `workbook_backups`.

## Schedule

The MOI Open Data current batch is designed around public release dates on the 1st, 11th, and 21st of each month. Schedule updates after those dates, or run monthly if lower latency is enough. A scheduled apply must leave local sync enabled so the next dry-run compares against the newest cloud snapshot.

Windows Task Scheduler baseline:

| Field | Value |
| --- | --- |
| Program | `python` |
| Start in | `C:\Data\school\vibe_coding` |
| Step 1 | `"$SkillDir\scripts\fetch_lvr_land.py" --data-dir "$DataDir" current` |
| Step 2 | `"$SkillDir\scripts\export_vendor_data.py" --data-dir "$DataDir" --workbook "$VendorWorkbook" --sheet "$TargetSheet" --city-code "$CityCode"` |
| Step 3 | `"$SkillDir\scripts\fetch_lvr_details.py" --data-dir "$DataDir" --overwrite` |
| Step 4 | `"$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId" --target-sheet "$TargetSheet" --city-name "$CityName"` |

## Common Failures

| Symptom | Response |
| --- | --- |
| Download is not a ZIP | Inspect official site availability and retry later |
| CSV headers changed | Stop and update `lvr-field-mapping.md` and scripts |
| All newly released late-month rows miss `主建物佔比` | Check `detail_ratio_report.json` cache coverage. If `api_max_dates` stops before `source_max_dates`, rerun `fetch_lvr_details.py` with `--refresh`; the script should auto-refresh stale groups by default |
| `Progress` not updating | Check whether `Data!A:B` or `Data!U:Y` formulas were overwritten |
| Newly inserted rows missing formula-derived city/month/area fields | Check whether `Data!A2:B2` or `Data!U2:Y2` formulas shifted from row 2 to the old first data row; reset the formula anchors |
| New rows duplicate existing rows | Recheck business dedupe key construction |
| `主建物佔比` blank | For pre-sale rows, inspect `detail_ratio_report.json`; if MOI QueryPrice `bs` is blank or no official match exists, leave the field blank |
| Local `vendor.xlsx` is stale | Run `sync_vendor_workbook.py`; inspect `vendor_workbook_sync_summary.json` and keep the previous snapshot in `workbook_backups` |
