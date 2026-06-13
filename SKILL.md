---
name: lvr-land-vendor-sheet
description: Download Taiwan MOI real-price registration LVR land Open Data, normalize Taipei pre-sale housing records, map useful official fields into the vendor Google Sheet or Excel Data format, deduplicate rows, validate formulas, and update the vendor workbook. Use when the user asks to update, inspect, automate, or troubleshoot the Taipei vendor real-price-registration Google Sheet or Excel workbook.
---

# LVR Land Vendor Sheet

Use this skill to maintain the vendor real-price-registration workbook for Taipei pre-sale housing data.

## Source And Target

- Official current ZIP: `https://plvr.land.moi.gov.tw/Download?type=zip&fileName=lvr_landcsv.zip`
- Official seasonal ZIP pattern: `https://plvr.land.moi.gov.tw/DownloadSeason?season=<ROC_SEASON>&type=zip&fileName=lvr_landcsv.zip`
- Target Google Sheet ID: user-provided with `--spreadsheet-id` or `LVR_VENDOR_SPREADSHEET_ID`
- Target detail tab: `Data`

## Required References

Read these before changing data:

1. `references/vendor-sheet-schema.md`
2. `references/lvr-field-mapping.md`
3. `references/runbook.md`

## Installed Skill Usage

Run commands from the project root that owns the local data folder, but invoke the bundled scripts from this skill directory. In examples below, set these values for the current user/project:

```powershell
$SkillDir = "$env:USERPROFILE\.codex\skills\lvr-land-vendor-sheet"
$DataDir = ".\house_price\data"
$SpreadsheetId = "<YOUR_GOOGLE_SHEET_ID>"
$VendorWorkbook = "$DataDir\vendor.xlsx"
```

Keep Google credentials outside the skill and outside the repository. Use Application Default Credentials on the machine, or pass a local service-account JSON path with `--credentials`.
`config.example.json` is a non-secret template for publishing; copy its values into environment variables or command-line arguments rather than committing a filled-in local config.

## Mandatory Workflow

1. Inspect the target Google Sheet metadata if a live Google Sheet update is requested.
2. Download or reuse the latest official LVR ZIP with `scripts/fetch_lvr_land.py current`.
3. Store raw ZIP, extracted CSV files, and normalized rows in SQLite.
4. Filter to `_縣市代碼 = A` and `_資料類型 = 預售屋` unless the user asks otherwise.
5. Transform official rows into the vendor `Data` schema.
6. For rows whose `主建物佔比` is blank, fetch official MOI QueryPrice rows with `scripts/fetch_lvr_details.py` and fill the vendor CSV from official `bs` values before any Google Sheet write. The script must not reuse a QueryPrice cache whose max official transaction date is older than the max source transaction date for that district/month; it auto-refreshes stale cache groups and reports `stale_date_range` in `detail_ratio_report.json`.
7. Build a business dedupe key from city, district, project name, address, unit number, trade date, and total price.
8. Generate a review CSV and dry-run report before any live write.
9. Before live Google Sheets writes, read cloud `Data!C:G` or another bounded key range and compare it with the local new-row CSV.
10. Report this pre-apply summary and wait for explicit user confirmation before writing:

```text
Local new rows: <N>
Already exists in cloud: <X>
Rows to insert: <N-X>
Insert position: top
Target range: Data!C2:T<end>
```

11. For Google Sheets updates, insert new records at the top of the detail list by inserting cells only in `Data!C:T` starting at row 2.
12. Immediately after top insertion, verify or reset the array formula anchors in `Data!A2:B2` and `Data!U2:Y2`; their formulas must still reference row 2 ranges such as `E2:E`, `C2:C`, `F2:F`, and `L2:L`, not shifted ranges such as `E83:E`.
13. Preserve formula columns `Data!A:B` and `Data!U:Y` except for this explicit formula-anchor repair.
14. Re-read `Data`, `Progress`, and one vendor summary tab after writing to verify formulas recalculated.

## Safety Rules

- Never overwrite the original Excel file.
- Never overwrite the whole `Data!A:Y` range in Google Sheets.
- Do not write data values into `Data!A:B` or `Data!U:Y`; these are formula-driven. Only rewrite `A2:B2` and `U2:Y2` when repairing their array formula anchors after top insertion.
- Do not insert whole sheet rows above row 2. Insert cells only in `Data!C:T`, otherwise the `ARRAYFORMULA` cells in `A:B` and `U:Y` can be pushed down and broken.
- Do not apply immediately after dry-run. Always show the cloud-dedupe summary and wait for explicit confirmation.
- Treat `Progress` and vendor summary tabs as computed output. Do not edit them unless the user explicitly asks to repair formulas.
- If the official CSV schema changes, stop and inspect headers before mapping.
- For `主建物佔比`, use this priority:
  1. Direct official main-building-area fields when present.
  2. Official MOI QueryPrice `bs` value fetched by `scripts/fetch_lvr_details.py`.
  3. Blank when no reliable official source exists.
- Do not backfill `主建物佔比` from historical vendor workbook rows. Past vendor values are not an approved source for this field.
- The MOI bulk pre-sale CSV currently does not include `主建物面積`; the website QueryPrice result does expose the official `bs` ratio used by the transaction detail modal.
- QueryPrice cache is only safe when it covers the newest source transaction date for the same district/month. If `detail_ratio_report.json` shows stale or unexpectedly low coverage, rerun `scripts/fetch_lvr_details.py` with `--refresh`.

## Commands

From the repository root:

```powershell
python "$SkillDir\scripts\fetch_lvr_land.py" --data-dir "$DataDir" current
python "$SkillDir\scripts\export_vendor_data.py" --data-dir "$DataDir" --workbook "$VendorWorkbook"
python "$SkillDir\scripts\fetch_lvr_details.py" --data-dir "$DataDir" --overwrite
python "$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId"
```

`fetch_lvr_details.py` normally reuses cached QueryPrice responses. It automatically refreshes any cached district/month group when the cached official rows do not reach the newest source transaction date in the current vendor CSV. Use `--refresh` only when you want to force all groups to be queried again.

The bundled `update_google_sheet.py` defaults to dry-run and writes a local payload only. To write through Google Sheets API after review:

```powershell
python "$SkillDir\scripts\update_google_sheet.py" --data-dir "$DataDir" --input "$DataDir\processed\vendor_data_new_rows_with_detail_ratio.csv" --spreadsheet-id "$SpreadsheetId" --apply --insert-position top
```

`--apply` uses Google Application Default Credentials by default. Pass `--credentials path\to\service-account.json` when using a service account. Share the target Google Sheet with the service-account email before running. Do not commit credential files.

Top insertion is the default. Apply mode first inserts cells in `Data!C:T` at row 2, shifts existing `C:T` data down, and writes the new records into `Data!C2:T<n>`. It does not insert whole rows.

Install apply-mode dependencies when needed:

```powershell
pip install -r "$SkillDir\scripts\requirements.txt"
```

Probe one known MOI row before changing the main pipeline when the endpoint behavior is uncertain:

```powershell
python "$SkillDir\scripts\probe_lvr_detail.py" --project 元利四季莊園 --unit A棟10F-A08號 --trade-date 0115/03/29 --total-price 2965 --total-area 31.52
```

## Validation

- Confirm `Data` header is exactly 25 columns.
- Confirm new rows have non-empty `建物坐落`, `建案名稱`, `交易日期`, and `總價(萬元)`.
- Confirm no duplicate business keys are appended.
- Confirm `Progress!A2` still contains `SORT(UNIQUE(Data!A2:Y),21,0)`.
- Confirm `Data!A2:B2` and `Data!U2:Y2` formulas still start from row 2 references after insertion.
- Confirm at least one vendor summary tab still returns numeric totals.
