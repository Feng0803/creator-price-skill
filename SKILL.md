---
name: lvr-land-vendor-sheet
description: Download and normalize Taiwan MOI real-price-registration pre-sale data for all 22 current counties and cities, resolve encoding-corrupted project names with evidence-backed web research, deduplicate each city against its own Google Spreadsheet, fill official QueryPrice detail fields, validate formulas, and safely update each independent Data sheet. Use when updating, inspecting, automating, or troubleshooting these city-specific vendor sheets.
---

# LVR Land Vendor Sheet

Maintain one independent Google Spreadsheet per county or city. Every target spreadsheet uses a single writable detail tab named `Data` with the schema in `references/vendor-sheet-schema.md`.

## Required References

Before changing data, read:

1. `references/vendor-sheet-schema.md`
2. `references/lvr-field-mapping.md`
3. `references/runbook.md`

Read `references/project-alias-resolution.md` when a project name contains `?` or another apparent replacement character.

Read `references/google-api-auth.md` only when authentication fails or the user asks to configure credentials.

## Target Routing

This repository includes `city-targets-top10.json`, the default target map for 21 independent Spreadsheets without 連江縣. `--cities configured` and named cities use this map automatically when no `--targets-file` is given. It routes by city but does not grant access: the user's Google credentials must have Editor permission on every selected target.

The bundled `references/project-name-aliases.json` is loaded automatically. Use `--targets-file` or `LVR_CITY_TARGETS_FILE` only to override city routing, such as for the complete 22-city collection. Keep user-specific maps private and never infer a missing target.

```json
{
  "targets": {
    "台北市": {"spreadsheet_id": "...", "sheet": "Data"},
    "高雄市": {"spreadsheet_id": "...", "sheet": "Data"}
  }
}
```

Treat routing as a safety boundary:

- Resolve the requested canonical city before selecting its target.
- Each city must have one non-empty, unique Spreadsheet ID.
- Every independent target must use the `Data` tab.
- Never infer a missing target or silently reuse another city's Spreadsheet ID.
- A legacy `--spreadsheet-id` is allowed only for exactly one selected city.

## Supported Cities

The program supports these 22 jurisdictions and MOI codes; the bundled target map currently configures 21:

```text
A 台北市  B 台中市  C 基隆市  D 台南市  E 高雄市  F 新北市
G 宜蘭縣  H 桃園市  I 嘉義市  J 新竹縣  K 苗栗縣  M 南投縣
N 彰化縣  O 新竹市  P 雲林縣  Q 嘉義縣  T 屏東縣  U 花蓮縣
V 台東縣  W 金門縣  X 澎湖縣  Z 連江縣
```

Normalize `臺北/臺中/臺南/臺東` variants to the canonical `台` names used by the target map.

## Preferred Batch Commands

Use one stable data directory for both phases. `$SkillDir` is the installed skill directory. Default routing needs no target-file argument:

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$DataDir = "$SkillDir\house_price\data"
$CredentialPath = "C:\private\lvr-service-account.json"

python "$SkillDir\scripts\run_batch_update.py" --cities configured --mode dry-run --data-dir "$DataDir" --credentials "$CredentialPath"
python "$SkillDir\scripts\run_batch_update.py" --cities configured --mode apply --skip-fetch --data-dir "$DataDir" --credentials "$CredentialPath"
```

The first command fetches the official current ZIP; the second reuses the same SQLite source after a clean dry-run. `--cities configured` selects exactly the bundled or explicitly supplied targets. Use `--targets-file` with a complete custom map for `--cities all`; never infer or reuse a target for 連江縣.

Cloud writes require explicit apply authorization. An initial request that explicitly says `apply`, names the scope, and asks to proceed after validation counts as approval; otherwise wait for approval after the dry-run:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities configured --mode apply --skip-fetch --data-dir "$DataDir" --credentials "$CredentialPath"
```

Pass `--credentials C:\path\to\service-account.json` when not using ADC. Keep credentials outside the repository and share every selected target Spreadsheet with the service-account email. Never print or commit the key.

## Workflow

1. Resolve the selected cities and their unique targets.
2. For apply mode, verify access, the full header, and formula anchors for every selected target before writing any city; use the combined one-request preflight.
3. Download the current MOI ZIP once and store normalized records in SQLite.
4. For each city, export only SQLite records newer than its last successful apply watermark. With no watermark, with `--trade-month`, or with `--full-history`, export the requested history instead.
5. Always read that city's cloud `Data!A:G` and deduplicate locally. Treat a candidate as existing when D `棟及號`, F `交易日期`, and G `總價(萬元)` match and either C `建物坐落` or E `建案名稱` also matches after normalization. Apply the same rule within the candidate batch. The incremental watermark is an optimization, never the final dedupe authority.
6. If a transformed project name still contains `?`, automatically run the evidence-backed alias-resolution loop below, update the local alias map, and rerun the affected cities. Ask the user only when reliable sources remain ambiguous or conflicting.
7. Load current town codes from the official MOI `/SERVICE/CITY/<code>/` endpoint, then query official QueryPrice only for cloud-new rows that need `主建物佔比`.
8. Run `update_google_sheet.py --pre-deduped` in dry-run mode and emit only compact summaries and a local payload; do not download `A:G` again.
9. Report each city's target, local candidates, cloud matches, rows to insert, formula status, detail-ratio coverage, and any aliases added with their sources.
10. If apply authorization was explicit in the initial request, proceed after a clean dry-run without asking redundantly; otherwise wait. Use `--skip-fetch` with the same data directory, target map, and alias file so apply reuses the verified official source. Recheck cloud dedupe and all-target schema/formula preflight before writing. In apply mode, insert only confirmed `C:T` cells at row 2, reset formula anchors, and read back the first and last inserted rows.

Do not paste full CSVs, cloud cell dumps, or payload JSON into chat. Read compact summary JSON files so cloud data does not consume model context.

## Incremental State And Quota Control

The batch runner stores per-city watermarks in `<data-dir>/processed/batch_update_state.json`. It advances a city only after that city's apply finishes successfully. Dry-runs, failed applies, and explicit `--trade-month` runs do not advance state. A processor-version or target Spreadsheet change discards the affected saved watermark and causes a safe full scan.

Use the default mode-specific delay between cities (2.5 seconds for dry-run and 8 seconds for apply). Google API calls retry HTTP 429 with bounded exponential backoff; idempotent reads and updates may also retry timeouts and transient 5xx responses. Non-idempotent cell insertion retries 429 only. Keep `--full-history` for periodic audits or recovery after replacing/restoring the SQLite database.

## Write Safety

- Dry-run must not write to Google Sheets.
- Do not insert whole rows. Insert cells only in `Data!C:T` starting at row 2.
- Do not write data values into `Data!A:B` or `Data!U:Y`.
- After top insertion, formulas in `Data!A2:B2` and `Data!U2:Y2` must still reference row 2 ranges such as `E2:E`, `C2:C`, `F2:F`, and `L2:L`.
- Never overwrite `Data!A:Y` as a whole.
- Apply preflight must finish for all selected targets before the first write. Cross-spreadsheet writes are not atomic, so stop on a runtime failure and rely on cloud dedupe for safe reruns.
- Do not run two apply jobs for the same city concurrently. The batch runner deliberately avoids a second full `A:G` read, and Google Sheets does not provide an atomic compare-and-append transaction for this workflow.
- Do not upload unresolved project names containing `?` unless the user explicitly approves `--allow-unknown-project-names`.
- Do not create an alias from an unsupported guess, a search-result title alone when location conflicts, or a different project with a similar name.
- Fill `主建物佔比` only from official bulk fields or official QueryPrice `bs`; otherwise leave it blank.
- QueryPrice cache is reusable only when it covers the newest source transaction date for the same city, district, and month.

## Required Dry-Run Report

For each city, report:

```text
City: <city>
Spreadsheet ID: <id>
Local candidates: <N>
Already exists in cloud: <X>
Exact cloud matches: <N>
Relaxed D/F/G + C/E matches: <N>
Rows to insert: <N-X>
Target range: Data!C2:T<end>
Formula verified: <true|false>
Main-building ratio filled: <N>
Main-building ratio blank: <N>
```

The local scripts perform API transfer and dedupe. Only summaries belong in model context.

## Automatic Project-Name Resolution

Treat replacement characters as a recoverable data-quality issue, not an immediate user blocker. Follow `references/project-alias-resolution.md` without waiting for a separate request:

1. Collect compact local context for every unresolved raw name: canonical city, district, address, transaction period, and developer or permit data when available.
2. Search the web using the name fragments plus location context. Prefer government, developer, official project, or sales-agent sources; corroborate with independent property sources when needed.
3. Add an alias only when the project identity and exact spelling meet the reference's evidence threshold. Make the smallest supported correction and preserve intentional brand characters such as `楽`, `舘`, or `彡`.
4. Patch `references/project-name-aliases.json`, validate it, and rerun dry-run for affected cities, then the requested full scope. Repeat until clean.
5. If evidence remains ambiguous or conflicting, report the candidate spellings and evidence and ask the user. Never bypass the issue with `--allow-unknown-project-names` during automated resolution.

The update request authorizes the read-only web research and local alias-file edits needed to complete that run. It does not authorize Google Sheets writes unless the user explicitly requested apply.

## Validation

- The selected target map has complete and unique targets.
- Every target has exactly the expected 25 `Data!A:Y` columns.
- Cloud dedupe reads only `Data!A:G`.
- No duplicate matching D/F/G plus either C or E is inserted.
- New rows contain `建物坐落`, `建案名稱`, `交易日期`, and `總價(萬元)`.
- Formula anchors remain at row 2 after insertion.
- A repeated run reports zero new rows unless the cloud or official release changed.
- The per-city SQLite watermark advances only after a successful apply, while cloud `A:G` dedupe still runs on every normal update.
- HTTP 429 retries are bounded, and cities are throttled instead of issuing an unpaced 22-city burst.
