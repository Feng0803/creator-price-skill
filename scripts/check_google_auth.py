from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from update_google_sheet import build_sheets_service


def spreadsheet_summary(service: Any, spreadsheet_id: str) -> dict[str, Any]:
    spreadsheet = (
        service.spreadsheets()
        .get(
            spreadsheetId=spreadsheet_id,
            fields="spreadsheetId,properties(title,locale,timeZone),sheets(properties(title,sheetId,index,gridProperties(rowCount,columnCount)))",
        )
        .execute()
    )
    return {
        "ok": True,
        "spreadsheet_id": spreadsheet.get("spreadsheetId", spreadsheet_id),
        "title": spreadsheet.get("properties", {}).get("title", ""),
        "locale": spreadsheet.get("properties", {}).get("locale", ""),
        "time_zone": spreadsheet.get("properties", {}).get("timeZone", ""),
        "sheets": [
            {
                "title": sheet.get("properties", {}).get("title", ""),
                "sheet_id": sheet.get("properties", {}).get("sheetId"),
                "index": sheet.get("properties", {}).get("index"),
                "row_count": sheet.get("properties", {}).get("gridProperties", {}).get("rowCount"),
                "column_count": sheet.get("properties", {}).get("gridProperties", {}).get("columnCount"),
            }
            for sheet in spreadsheet.get("sheets", [])
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check local Google Sheets API credentials without printing secrets.")
    parser.add_argument(
        "--spreadsheet-id",
        default=os.environ.get("LVR_VENDOR_SPREADSHEET_ID", ""),
        help="Spreadsheet ID to read. Defaults to LVR_VENDOR_SPREADSHEET_ID.",
    )
    parser.add_argument("--credentials", default=None, help="Optional service-account JSON path. Defaults to ADC.")
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = build_parser().parse_args()
    spreadsheet_id = str(args.spreadsheet_id or "").strip()
    if not spreadsheet_id:
        print(json.dumps({"ok": False, "error": "Missing --spreadsheet-id or LVR_VENDOR_SPREADSHEET_ID."}, indent=2))
        return 2

    try:
        service = build_sheets_service(args.credentials)
        print(json.dumps(spreadsheet_summary(service, spreadsheet_id), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
