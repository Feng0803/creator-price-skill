# Runbook

## Configuration

Copy `config.example.json` to a private ignored file such as `city-targets.json` and fill each city's independent Spreadsheet ID. Every target tab is `Data`.

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
$DataDir = ".\house_price\data"
$TargetsFile = "C:\private\city-targets.json"
$CredentialPath = "C:\private\lvr-service-account.json"
```

The service account must be an editor on every selected Spreadsheet. A missing city, blank ID, duplicate ID, or non-`Data` tab is a configuration error.

## Dry Run

Single city:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities 新竹市 --mode dry-run --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

Selected cities:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities 新北市 桃園市 高雄市 --mode dry-run --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

All 22 cities and counties:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode dry-run --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

Every city explicitly configured in a partial private target map:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities configured --mode dry-run --full-history --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

`configured` selects only the unique canonical cities present in the target file, in file order. Use it for an intentionally incomplete collection such as a 21-Sheet folder without 連江縣; `all` continues to require all 22 jurisdictions.

The current MOI ZIP is downloaded once. For each selected city the batch then:

1. Exports transformed candidates.
2. Reads `Data!A:G` once from that city's target.
3. Filters cloud-existing rows before QueryPrice calls using equal D/F/G plus equal C or E.
4. Loads official town codes dynamically.
5. Fetches QueryPrice details only for cloud-new rows.
6. Passes the filtered CSV as `--pre-deduped` and produces a dry-run summary without downloading `A:G` again.

Dry-run performs cloud reads but no writes. Do not run two apply jobs for the same city concurrently: another writer could add a matching row after the filter read and before this job writes.

## Automatic Alias Recovery

If any city stops because a project name contains `?` or another replacement character, continue the requested run automatically:

1. Read `references/project-alias-resolution.md`.
2. Extract compact location context for each raw name from SQLite or the source JSON.
3. Research the correct spelling on the web and apply only evidence-supported mappings to `references/project-name-aliases.json`.
4. Validate the JSON and run the relevant tests.
5. Rerun the affected cities in dry-run mode, then rerun the original requested scope.

Do not require the user to separately ask for web research. Ask only for names that remain ambiguous after the prescribed checks. Include the mappings and supporting source links in the dry-run report.

## Incremental Runs And API Quotas

By default, the batch runner reads `<data-dir>/processed/batch_update_state.json` and exports only SQLite rows discovered after each city's last successful apply. The first run has no watermark and therefore performs one full-history scan. Cloud `Data!A:G` dedupe still runs every time.

State advances city by city only after a successful apply. It does not advance after dry-run, failure, or a `--trade-month` run. Use a full audit after restoring/replacing SQLite or when deliberately rechecking all history:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode dry-run --full-history --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

The default mode-specific city delay (2.5 seconds for dry-run and 8 seconds for apply) spreads API calls across the quota window. HTTP 429 uses bounded exponential backoff; reads and idempotent updates also retry transient 5xx responses. Tune only when necessary with `--city-delay-seconds`, `--google-max-retries`, `--google-retry-base-seconds`, and `--google-retry-max-seconds`.

## Review

Read `<data-dir>/processed/batch_update_summary.json` and the per-city summary files. Do not load full CSVs or payloads into chat.

Review per city:

```text
Spreadsheet ID
Local candidates
Already exists in cloud
Exact cloud matches
Relaxed D/F/G + C/E matches
Duplicate input rows
Rows to insert
Target range
Formula verified
Main-building ratio filled/blank
```

Stop if a project name remains unresolved after automatic alias recovery, a required field is missing, a formula anchor is invalid, or the wrong Spreadsheet is selected.

## Apply

Google Sheets writes always require explicit apply authorization. The authorization can be supplied in the initial request; when the user explicitly requests apply for a named scope after validation, do not require a redundant second confirmation.

After explicit user approval:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode apply --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

For a single-prompt end-to-end run, the user can say:

```text
Use $lvr-land-vendor-sheet to fetch the latest pre-sale data for all cities. Automatically research and repair any corrupted project names, complete a dry-run, and if every validation passes, apply all cities. I explicitly authorize this apply.
```

This is both the requested scope and explicit write approval. Still stop before writing if alias evidence is ambiguous, schema validation fails, or another safety check fails.

Before the first write, apply mode verifies every selected target's access, full `Data!A1:Y1` header, and formula anchors with one read request per city. If any target fails, no city is written.

Each city inserts its already-filtered rows into only `Data!C:T` at row 2, resets `Data!A2:B2` and `Data!U2:Y2`, and reads back the inserted boundary rows. Cross-Spreadsheets writes cannot be atomic; if a runtime failure occurs after writing begins, stop and rerun after fixing it. The next run's cloud dedupe skips rows that already succeeded.

## Legacy Single-City Mode

For transition only, one city can still use a direct ID:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities 台北市 --mode dry-run --data-dir "$DataDir" --spreadsheet-id "<ID>"
```

The command rejects a direct `--spreadsheet-id` when more than one city is selected.

## Common Failures

| Symptom | Response |
| --- | --- |
| Target config rejected | Check canonical city names, missing IDs, duplicate IDs, and `sheet: Data` |
| Permission denied | Share every selected Spreadsheet with the service account or repair ADC |
| Header mismatch | Confirm the target is that city's independent template and `Data!A1:Y1` is unchanged |
| Formula mismatch | Restore `Data!A2:B2` and `Data!U2:Y2` before apply |
| QueryPrice district not found | Inspect the official `/SERVICE/CITY/<code>/` result and the source district name |
| Unresolved project `?` | Run `references/project-alias-resolution.md`, add an evidence-supported mapping, and rerun; ask the user only if ambiguity remains |
| Repeated rows | Inspect the A:G business-key normalization and rerun dry-run |
| Google API 429 | Let bounded backoff retry; keep the default city delay or increase it |
| Restored/replaced SQLite | Run once with `--full-history`; cloud A:G dedupe prevents re-uploading existing rows |
