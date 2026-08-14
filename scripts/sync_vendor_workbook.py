from __future__ import annotations

import argparse
import json
import os
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import google.auth
import openpyxl
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

from update_google_sheet import SCOPES, VENDOR_HEADERS


EXPORT_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
REQUIRED_DETAIL_SHEETS = ["Data", "新北市", "桃園市", "新竹市", "新竹縣", "台中市", "台南市", "高雄市"]
REQUIRED_SUPPORTING_SHEETS = ["Progress"]


def build_credentials(credentials_path: str | None) -> Any:
    if credentials_path:
        return service_account.Credentials.from_service_account_file(
            credentials_path,
            scopes=SCOPES,
        )
    credentials, _ = google.auth.default(scopes=SCOPES)
    return credentials


def last_data_row(worksheet: Any) -> int:
    last = 1
    for index, row in enumerate(
        worksheet.iter_rows(min_col=3, max_col=20, values_only=True),
        start=1,
    ):
        if index > 1 and any(str(value or "").strip() for value in row):
            last = index
    return last


def validate_workbook(path: Path) -> dict[str, Any]:
    if not zipfile.is_zipfile(path):
        raise RuntimeError(f"Downloaded file is not a valid XLSX archive: {path}")

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=False)
    try:
        required = REQUIRED_DETAIL_SHEETS + REQUIRED_SUPPORTING_SHEETS
        missing_sheets = [name for name in required if name not in workbook.sheetnames]
        if missing_sheets:
            raise RuntimeError(f"Workbook is missing required sheets: {', '.join(missing_sheets)}")

        rows: dict[str, int] = {}
        for sheet_name in REQUIRED_DETAIL_SHEETS:
            worksheet = workbook[sheet_name]
            headers = [
                str(worksheet.cell(row=1, column=column).value or "")
                for column in range(1, len(VENDOR_HEADERS) + 1)
            ]
            if headers != VENDOR_HEADERS:
                raise RuntimeError(f"Workbook sheet header mismatch: {sheet_name}!A1:Y1")
            rows[sheet_name] = last_data_row(worksheet)

        progress_value = workbook["Progress"]["A2"].value
        progress_a2 = str(getattr(progress_value, "text", progress_value) or "")
        if "UNIQUE(Data!A2:Y" not in progress_a2.replace(" ", ""):
            raise RuntimeError("Workbook Progress!A2 does not contain the expected Data unique formula.")

        return {
            "sheet_count": len(workbook.sheetnames),
            "detail_last_data_rows": rows,
            "progress_formula_verified": True,
        }
    finally:
        workbook.close()


def export_xlsx(
    spreadsheet_id: str,
    destination: Path,
    credentials_path: str | None,
    timeout: int,
) -> dict[str, Any]:
    credentials = build_credentials(credentials_path)
    session = AuthorizedSession(credentials)
    url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
    response = session.get(url, stream=True, timeout=timeout)
    try:
        response.raise_for_status()
        content_type = str(response.headers.get("content-type") or "").split(";", 1)[0].strip()
        if content_type != EXPORT_MIME_TYPE:
            raise RuntimeError(f"Unexpected Google export content type: {content_type or '<empty>'}")

        byte_count = 0
        with destination.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                handle.write(chunk)
                byte_count += len(chunk)
        if byte_count < 1024:
            raise RuntimeError(f"Google export is unexpectedly small: {byte_count} bytes")
        return {
            "content_type": content_type,
            "downloaded_bytes": byte_count,
        }
    finally:
        response.close()
        session.close()


def timestamped_backup_path(workbook_path: Path, backup_dir: Path) -> Path:
    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    candidate = backup_dir / f"{workbook_path.stem}_{stamp}{workbook_path.suffix}"
    counter = 1
    while candidate.exists():
        candidate = backup_dir / f"{workbook_path.stem}_{stamp}_{counter}{workbook_path.suffix}"
        counter += 1
    return candidate


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export the cloud vendor Google Sheet to a validated local XLSX snapshot."
    )
    parser.add_argument("--spreadsheet-id", required=True)
    parser.add_argument("--workbook", required=True)
    parser.add_argument("--credentials", default=None)
    parser.add_argument("--backup-dir", default=None)
    parser.add_argument("--summary-output", default=None)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Download and validate the cloud XLSX without replacing the local workbook.",
    )
    parser.add_argument(
        "--allow-row-decrease",
        action="store_true",
        help="Allow a cloud snapshot whose detail tab has fewer data rows than the current local workbook.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    spreadsheet_id = str(args.spreadsheet_id).strip()
    if not spreadsheet_id:
        raise SystemExit("Missing --spreadsheet-id.")

    workbook_path = Path(args.workbook).resolve()
    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    backup_dir = (
        Path(args.backup_dir).resolve()
        if args.backup_dir
        else workbook_path.parent / "workbook_backups"
    )
    summary_output = (
        Path(args.summary_output).resolve()
        if args.summary_output
        else workbook_path.parent / "processed" / "vendor_workbook_sync_summary.json"
    )

    local_before: dict[str, Any] | None = None
    temp_path: Path | None = None
    backup_path: Path | None = None
    installed = False
    try:
        local_before = validate_workbook(workbook_path) if workbook_path.exists() else None
        original_mode = workbook_path.stat().st_mode & 0o777 if workbook_path.exists() else 0o600
        temp_handle = tempfile.NamedTemporaryFile(
            prefix=f".{workbook_path.stem}.",
            suffix=workbook_path.suffix,
            dir=workbook_path.parent,
            delete=False,
        )
        temp_path = Path(temp_handle.name)
        temp_handle.close()

        export_report = export_xlsx(
            spreadsheet_id,
            temp_path,
            args.credentials,
            args.timeout,
        )
        cloud_snapshot = validate_workbook(temp_path)

        if local_before and not args.allow_row_decrease:
            decreases = {
                sheet: {
                    "local": local_before["detail_last_data_rows"][sheet],
                    "cloud": cloud_snapshot["detail_last_data_rows"][sheet],
                }
                for sheet in REQUIRED_DETAIL_SHEETS
                if cloud_snapshot["detail_last_data_rows"][sheet]
                < local_before["detail_last_data_rows"][sheet]
            }
            if decreases:
                raise RuntimeError(f"Cloud workbook row count decreased; refusing replacement: {decreases}")

        if not args.check_only:
            if workbook_path.exists():
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup_path = timestamped_backup_path(workbook_path, backup_dir)
                os.replace(workbook_path, backup_path)
            try:
                os.chmod(temp_path, original_mode)
                os.replace(temp_path, workbook_path)
                installed = True
            except Exception:
                if backup_path and backup_path.exists() and not workbook_path.exists():
                    os.replace(backup_path, workbook_path)
                raise

        payload = {
            "status": "ok",
            "mode": "check-only" if args.check_only else "sync",
            "spreadsheet_id": spreadsheet_id,
            "workbook": str(workbook_path),
            "backup": str(backup_path) if backup_path else None,
            "installed": installed,
            "local_before": local_before,
            "cloud_snapshot": cloud_snapshot,
            **export_report,
            "finished_at": datetime.now(timezone.utc).isoformat(),
        }
        write_json(summary_output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        payload = {
            "status": "failed",
            "mode": "check-only" if args.check_only else "sync",
            "spreadsheet_id": spreadsheet_id,
            "workbook": str(workbook_path),
            "backup": str(backup_path) if backup_path else None,
            "installed": installed,
            "error": str(exc),
            "finished_at": datetime.now(timezone.utc).isoformat(),
        }
        write_json(summary_output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
