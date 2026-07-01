# Google API Authentication

Use this reference when local Google Sheets API apply mode fails, when setting up a new machine, or when the user asks how to avoid connector payload uploads.

## Preferred Modes

### Application Default Credentials

Use ADC for a single trusted developer machine:

```powershell
gcloud auth application-default login
```

Or use the bundled setup helper:

```powershell
python scripts/setup_google_adc.py --login --spreadsheet-id <SPREADSHEET_ID>
```

For a terminal that cannot open a browser, use:

```powershell
python scripts/setup_google_adc.py --login --no-launch-browser --spreadsheet-id <SPREADSHEET_ID>
```

Verify access without starting a login flow:

```powershell
python scripts/setup_google_adc.py --spreadsheet-id <SPREADSHEET_ID>
python scripts/check_google_auth.py --spreadsheet-id <SPREADSHEET_ID>
```

### Service Account

Use a service account for repeatable automation:

1. Create a Google Cloud service account.
2. Enable the Google Sheets API in the same Google Cloud project.
3. Download the service-account JSON to a folder outside the repo.
4. Share the target Google Sheet with the service-account email.
5. Run either with an environment variable:

```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS="C:\safe\path\service-account.json"
python scripts/check_google_auth.py --spreadsheet-id <SPREADSHEET_ID>
```

or pass the credential path explicitly:

```powershell
python scripts/check_google_auth.py --spreadsheet-id <SPREADSHEET_ID> --credentials C:\safe\path\service-account.json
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
  "title": "skill測試",
  "sheets": [
    { "title": "Data" },
    { "title": "新竹市" }
  ]
}
```

If auth fails, fix local credentials before using apply mode. Use the Google Drive connector only as a small-payload fallback.

## Apply Preflight

`run_batch_update.py --mode apply` enforces a credential preflight:

- If `--credentials` is provided, the service-account path is passed to `update_google_sheet.py`.
- If `--credentials` is not provided, the runner calls:

```powershell
python scripts/setup_google_adc.py --spreadsheet-id <SPREADSHEET_ID>
```

- If ADC is not ready, the runner stops before fetching or writing and prints the login command:

```powershell
python scripts/setup_google_adc.py --login --spreadsheet-id <SPREADSHEET_ID>
```

- For headless terminals:

```powershell
python scripts/setup_google_adc.py --login --no-launch-browser --spreadsheet-id <SPREADSHEET_ID>
```

Do not fall back to connector uploads unless the user explicitly asks for connector fallback.
