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

The current MOI ZIP is downloaded once. For each selected city the batch then:

1. Exports transformed candidates.
2. Reads `Data!A:G` once from that city's target.
3. Filters cloud-existing rows before QueryPrice calls.
4. Loads official town codes dynamically.
5. Fetches QueryPrice details only for cloud-new rows.
6. Passes the filtered CSV as `--pre-deduped` and produces a dry-run summary without downloading `A:G` again.

Dry-run performs cloud reads but no writes. Do not run two apply jobs for the same city concurrently: another writer could add a matching row after the filter read and before this job writes.

## Review

Read `<data-dir>/processed/batch_update_summary.json` and the per-city summary files. Do not load full CSVs or payloads into chat.

Review per city:

```text
Spreadsheet ID
Local candidates
Already exists in cloud
Duplicate input rows
Rows to insert
Target range
Formula verified
Main-building ratio filled/blank
```

Stop if a project name still contains `?`, a required field is missing, a formula anchor is invalid, or the wrong Spreadsheet is selected.

## Apply

Only after explicit user approval:

```powershell
python "$SkillDir\scripts\run_batch_update.py" --cities all --mode apply --data-dir "$DataDir" --targets-file "$TargetsFile" --credentials "$CredentialPath"
```

Before the first write, apply mode verifies every selected target's access, `Data!A1:G1` headers, and formula anchors. If any target fails, no city is written.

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
| Unresolved project `?` | Add a confirmed entry to `references/project-name-aliases.json`, then rerun |
| Repeated rows | Inspect the A:G business-key normalization and rerun dry-run |
