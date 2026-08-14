---
name: lvr-land-vendor-sheet
description: Download Taiwan MOI real-price registration LVR land Open Data, normalize supported-city pre-sale housing records, update and validate the vendor Google Sheet, and synchronize a verified cloud XLSX snapshot back to the local vendor workbook. Use when the user asks to update, inspect, sync, automate, or troubleshoot the vendor real-price-registration Google Sheet or Excel workbook for Taipei, New Taipei, Taoyuan, Hsinchu City, Hsinchu County, Taichung, Tainan, or Kaohsiung.
---

# LVR Land Vendor Sheet

Use this skill to maintain the vendor real-price-registration workbook for supported city pre-sale housing data.

## Source And Target

- Official current ZIP: `https://plvr.land.moi.gov.tw/Download?type=zip&fileName=lvr_landcsv.zip`
- Official seasonal ZIP pattern: `https://plvr.land.moi.gov.tw/DownloadSeason?season=<ROC_SEASON>&type=zip&fileName=lvr_landcsv.zip`
- Target Google Sheet ID: user-provided with `--spreadsheet-id` or `LVR_VENDOR_SPREADSHEET_ID`
- Target detail tabs: `Data` for 台北市, then `新北市`, `桃園市`, `新竹市`, `新竹縣`, `台中市`, `台南市`, `高雄市`
- Local workbook: after a fully successful apply, export and validate the cloud workbook, back up the existing file, then replace the configured `vendor.xlsx` snapshot.

## Supported Cities

| City | MOI city code | Target detail tab |
| --- | --- | --- |
| 台北市 | `A` | `Data` |
| 新北市 | `F` | `新北市` |
| 桃園市 | `H` | `桃園市` |
| 新竹市 | `O` | `新竹市` |
| 新竹縣 | `J` | `新竹縣` |
| 台中市 | `B` | `台中市` |
| 台南市 | `D` | `台南市` |
| 高雄市 | `E` | `高雄市` |

## Required References

Read these before changing data:

1. `references/vendor-sheet-schema.md`
2. `references/lvr-field-mapping.md`
3. `references/runbook.md`

Read `references/google-api-auth.md` only when local Google Sheets API authentication fails or the user asks how to set up credentials.

## Installed Skill Usage

Run commands from the project root that owns the local data folder, but invoke the bundled scripts from the installed skill directory. Treat `$SkillDir` as the folder that contains this skill's `SKILL.md`, `scripts/`, and `references/`; do not assume it lives inside the user's project repository. In Codex this is often under `$env:USERPROFILE\.codex\skills\lvr-land-vendor-sheet`; in Claude Code or another agent, use that platform's installed skill/package path.

In examples below, set these values for the current user/project:

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$DataDir = ".\house_price\data"
$SpreadsheetId = "<YOUR_GOOGLE_SHEET_ID>"
$VendorWorkbook = "$DataDir\vendor.xlsx"
$CityCode = "A"
$CityName = "台北市"
$TargetSheet = "Data"
```

Keep Google credentials outside the skill and outside the repository. Use Application Default Credentials on the machine, set `GOOGLE_APPLICATION_CREDENTIALS` to a local service-account JSON path, or pass that path with `--credentials`.
`config.example.json` is a non-secret template for publishing; copy its values into environment variables or command-line arguments rather than committing a filled-in local config.

To set up or verify local ADC, use `scripts/setup_google_adc.py`. Run it without `--login` to check current ADC status, and only pass `--login` when the user explicitly wants to start Google login.

## Local Google API Write Mode

Prefer local Google Sheets API scripts for live writes. Do not emit row payloads into chat and do not use connector batch payloads for normal updates.

Before any apply-mode batch without `--credentials`, `run_batch_update.py` verifies ADC with `setup_google_adc.py --spreadsheet-id <id>`. If ADC is missing, stop and tell the user to run `setup_google_adc.py --login`; do not fall back to connector upload unless the user explicitly asks for connector fallback.

For single-city, selected-city, or all-city updates, use:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities 新竹市 --mode dry-run --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
python "$SkillDir\scripts\run_batch_update.py" --cities 新竹市 --mode apply --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
python "$SkillDir\scripts\run_batch_update.py" --cities 新北市 桃園市 高雄市 --mode dry-run --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode dry-run --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
```

After running the batch script, read only summary JSON files such as `<data-dir>/processed/batch_update_summary.json` and city update summaries. Do not read or paste `google_sheet_payload*.json`, full CSV rows, large `batchUpdate` request bodies, or full Google Sheet cell dumps unless debugging a failure.

Use the Google Drive connector only when local Google API credentials are unavailable and the payload is small enough to review safely.

## Mandatory Workflow

1. Inspect the target Google Sheet metadata if a live Google Sheet update is requested.
2. Download or reuse the latest official LVR ZIP with `scripts/fetch_lvr_land.py current`.
3. Store raw ZIP, extracted CSV files, and normalized rows in SQLite.
4. Select the requested city from the Supported Cities table; default to `A` / `台北市` / `Data` only when the user does not specify a city.
5. Filter to the selected `_縣市代碼` and `_資料類型 = 預售屋` unless the user asks otherwise.
6. Transform official rows into the vendor city-tab schema.
   - Apply `references/project-name-aliases.json` before building dedupe keys.
   - If a transformed project name still contains `?`, stop and ask the user for the correct mapping before any write.
7. For rows whose `主建物佔比` is blank, fetch official MOI QueryPrice rows with `scripts/fetch_lvr_details.py` and fill the vendor CSV from official `bs` values before any Google Sheet write. QueryPrice matching must normalize source and official project names with the same `references/project-name-aliases.json` mapping used during export, so renamed projects such as official `?` names still match corrected vendor names. The script must not reuse a QueryPrice cache whose max official transaction date is older than the max source transaction date for that district/month; it auto-refreshes stale cache groups and reports `stale_date_range` in `detail_ratio_report.json`.
8. Build a business dedupe key from city, district, project name, address, unit number, trade date, and total price.
9. Generate a review CSV and dry-run report before any live write.
10. Before live Google Sheets writes, read cloud `<TargetSheet>!C:G` or another bounded key range and compare it with the local new-row CSV.
11. Report this pre-apply summary and wait for explicit user confirmation before writing:

```text
Local new rows: <N>
Already exists in cloud: <X>
Rows to insert: <N-X>
Insert position: top
Target range: <TargetSheet>!C2:T<end>
```

12. For Google Sheets updates, insert new records at the top of the selected detail list by inserting cells only in `<TargetSheet>!C:T` starting at row 2.
13. Immediately after top insertion, verify or reset the array formula anchors in `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2`; their formulas must still reference row 2 ranges such as `E2:E`, `C2:C`, `F2:F`, and `L2:L`, not shifted ranges such as `E83:E`.
14. Preserve formula columns `<TargetSheet>!A:B` and `<TargetSheet>!U:Y` except for this explicit formula-anchor repair.
15. Re-read `<TargetSheet>` after writing; also re-read `Progress` and one vendor summary tab when updating `Data`.
16. After every requested city succeeds, run `scripts/sync_vendor_workbook.py` to export the complete cloud workbook, validate required sheets and headers, preserve a timestamped backup, and replace the configured local `vendor.xlsx`. Skip local replacement when any city or workbook validation fails.

## Safety Rules

- Never replace the local Excel file without first preserving the existing file in a timestamped backup. Validate the downloaded XLSX before replacement and restore the backup if installation fails.
- Never overwrite the whole `<TargetSheet>!A:Y` range in Google Sheets.
- Do not write data values into `<TargetSheet>!A:B` or `<TargetSheet>!U:Y`; these are formula-driven. Only rewrite `A2:B2` and `U2:Y2` when repairing their array formula anchors after top insertion.
- Do not insert whole sheet rows above row 2. Insert cells only in `<TargetSheet>!C:T`, otherwise the `ARRAYFORMULA` cells in `A:B` and `U:Y` can be pushed down and broken.
- Do not apply immediately after dry-run. Always show the cloud-dedupe summary and wait for explicit confirmation.
- For apply mode, require either working ADC or an explicit `--credentials` service-account path. If neither is available, stop before fetching/uploading and give the ADC setup command.
- Treat `Progress` and vendor summary tabs as computed output. Do not edit them unless the user explicitly asks to repair formulas.
- If the official CSV schema changes, stop and inspect headers before mapping.
- Do not upload project names that still contain `?` unless the user explicitly approves `--allow-unknown-project-names`. Add confirmed corrections to `references/project-name-aliases.json` and rerun so dedupe keys use corrected names.
- For `主建物佔比`, use this priority:
  1. Direct official main-building-area fields when present.
  2. Official MOI QueryPrice `bs` value fetched by `scripts/fetch_lvr_details.py`.
  3. Blank when no reliable official source exists.
- Do not backfill `主建物佔比` from historical vendor workbook rows. Past vendor values are not an approved source for this field.
- The MOI bulk pre-sale CSV currently does not include `主建物面積`; the website QueryPrice result does expose the official `bs` ratio used by the transaction detail modal.
- QueryPrice cache is only safe when it covers the newest source transaction date for the same district/month. If `detail_ratio_report.json` shows stale or unexpectedly low coverage, rerun `scripts/fetch_lvr_details.py` with `--refresh`.

## Commands

From the repository root:

Preferred batch entrypoint:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities 新竹市 --mode dry-run --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
python "$SkillDir\scripts\run_batch_update.py" --cities 新竹市 --mode apply --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode dry-run --data-dir "$DataDir" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook"
```

Low-level manual steps:

```powershell
python "$SkillDir\scripts\fetch_lvr_land.py" --data-dir "$DataDir" current
python "$SkillDir\scripts\export_vendor_data.py" --data-dir "$DataDir" --workbook "$VendorWorkbook" --sheet "$TargetSheet" --city-code "$CityCode"
python "$SkillDir\scripts\fetch_lvr_details.py" --data-dir "$DataDir" --overwrite
python "$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId" --target-sheet "$TargetSheet" --city-name "$CityName"
```

`fetch_lvr_details.py` normally reuses cached QueryPrice responses. It automatically refreshes any cached district/month group when the cached official rows do not reach the newest source transaction date in the current vendor CSV. Use `--refresh` only when you want to force all groups to be queried again.

The bundled `update_google_sheet.py` defaults to dry-run and writes a local payload only. To write through Google Sheets API after review:

```powershell
python "$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId" --target-sheet "$TargetSheet" --city-name "$CityName" --apply --insert-position top
```

`--apply` uses Google Application Default Credentials by default. Pass `--credentials path\to\service-account.json` when using a service account. Share the target Google Sheet with the service-account email before running. Do not commit credential files.

Top insertion is the default. Apply mode first inserts cells in `<TargetSheet>!C:T` at row 2, shifts existing `C:T` data down, and writes the new records into `<TargetSheet>!C2:T<n>`. It does not insert whole rows. A fully successful `run_batch_update.py --mode apply` then synchronizes the verified cloud workbook into the configured local workbook by default. Use `--no-sync-local-after-apply` only when the user explicitly wants to keep the local snapshot unchanged.

Run a standalone cloud-to-local sync when an apply required manual recovery or when only the local snapshot is stale:

```powershell
python "$SkillDir\scripts\sync_vendor_workbook.py" --spreadsheet-id "$SpreadsheetId" --workbook "$VendorWorkbook" --credentials "<SERVICE_ACCOUNT_JSON>"
```

Install apply-mode dependencies when needed:

```powershell
pip install -r "$SkillDir\scripts\requirements.txt"
```

Set up or verify local ADC when apply mode cannot authenticate:

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --spreadsheet-id "$SpreadsheetId"
python "$SkillDir\scripts\setup_google_adc.py" --login --spreadsheet-id "$SpreadsheetId"
```

Probe one known MOI row before changing the main pipeline when the endpoint behavior is uncertain:

```powershell
python "$SkillDir\scripts\probe_lvr_detail.py" --project 元利四季莊園 --unit A棟10F-A08號 --trade-date 0115/03/29 --total-price 2965 --total-area 31.52
```

## Validation

- Confirm the target detail tab header is exactly 25 columns.
- Confirm new rows have non-empty `建物坐落`, `建案名稱`, `交易日期`, and `總價(萬元)`.
- Confirm no duplicate business keys are appended.
- Confirm `Progress!A2` still contains `SORT(UNIQUE(Data!A2:Y),21,0)`.
- Confirm `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2` formulas still start from row 2 references after insertion.
- Confirm at least one vendor summary tab still returns numeric totals.
- Confirm the synchronized local workbook has all required tabs, exact 25-column detail headers, the expected `Progress!A2` formula, and detail-row counts that do not decrease unless explicitly approved.
