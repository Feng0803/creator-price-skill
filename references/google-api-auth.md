# Google API Authentication

Use this reference when local Google Sheets API apply mode fails, when setting up a new machine, or when the user asks how to avoid connector payload uploads.

## Skill Location

After the skill is installed into Codex, Claude Code, or another agent platform, set `$SkillDir` to the installed folder that contains `SKILL.md`, `scripts/`, and `references/`. Do not assume the development path exists on the user's machine.

```powershell
$SkillDir = "<INSTALLED_SKILL_DIR>"
```

Examples:

```powershell
# Common Codex install path
$SkillDir = "$env:USERPROFILE\.codex\skills\lvr-land-vendor-sheet"

# Generic agent install path
$SkillDir = "<path provided by the platform>"
```

## Preferred Modes

### Application Default Credentials

Google Sheets is outside gcloud's default ADC scopes. A plain `gcloud auth application-default login` can succeed but still produce `ACCESS_TOKEN_SCOPE_INSUFFICIENT`. Create a Desktop OAuth client and use its downloaded client JSON:

```powershell
$ClientIdFile = "C:\private\desktop-oauth-client.json"
python "$SkillDir\scripts\setup_google_adc.py" --login --client-id-file "$ClientIdFile" --spreadsheet-id <SPREADSHEET_ID>
```

For a terminal that cannot launch a browser:

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --login --no-launch-browser --client-id-file "$ClientIdFile" --spreadsheet-id <SPREADSHEET_ID>
```

Verify access without starting a login flow:

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --spreadsheet-id <SPREADSHEET_ID>
python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id <SPREADSHEET_ID>
```

### Service Account

Use a service account for repeatable automation; this is the preferred mode for all-city batch runs:

1. Create a Google Cloud service account.
2. Enable the Google Sheets API in the same Google Cloud project.
3. Download the service-account JSON to a per-user secrets folder outside the repo and outside `$SkillDir`.
4. Share the target Google Sheet with the service-account email.
5. Run either with an environment variable:

```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS="C:\Users\<you>\.config\lvr-land-vendor-sheet\service-account.json"
python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id <SPREADSHEET_ID>
```

or pass the credential path explicitly:

```powershell
$CredentialPath = "C:\Users\<you>\.config\lvr-land-vendor-sheet\service-account.json"
python "$SkillDir\scripts\check_google_auth.py" --spreadsheet-id <SPREADSHEET_ID> --credentials $CredentialPath
```

## Do Not Commit

Keep all credential files outside the skill folder and outside the repository.

The repo should ignore:

```gitignore
config.local.json
.env
*.credentials.json
*service-account*.json
application_default_credentials.json
```

## Verification

`check_google_auth.py` should print only spreadsheet metadata and sheet titles. It must not print credential contents, tokens, private keys, or local credential JSON.

Successful output should look like:

```json
{
  "ok": true,
  "title": "台北市預售屋實價登錄",
  "sheets": [
    { "title": "Data" }
  ]
}
```

If auth fails, fix local credentials before using apply mode. Access through a Google Drive connector does not grant the local Python process an ADC token. Use the connector only as a small-payload fallback.

## Apply Preflight

`run_batch_update.py --mode apply` enforces a credential preflight:

- If `--credentials` is provided, the service-account path is passed to `update_google_sheet.py`.
- If `--credentials` is not provided, the runner uses local ADC and verifies each selected target directly:

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --spreadsheet-id <SPREADSHEET_ID>
```

- If ADC lacks the Sheets scope, use a service account or rerun the setup helper with a Desktop OAuth client:

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --login --client-id-file <desktop-oauth-client.json> --spreadsheet-id <SPREADSHEET_ID>
```

- For headless terminals:

```powershell
python "$SkillDir\scripts\setup_google_adc.py" --login --no-launch-browser --client-id-file <desktop-oauth-client.json> --spreadsheet-id <SPREADSHEET_ID>
```

Do not fall back to connector uploads unless the user explicitly asks for connector fallback.
