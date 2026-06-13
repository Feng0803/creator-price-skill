from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any


DEFAULT_DATA_DIR = "house_price/data"
DEFAULT_SPREADSHEET_ID = os.environ.get("LVR_VENDOR_SPREADSHEET_ID", "")
SPREADSHEET_ID = DEFAULT_SPREADSHEET_ID
DATA_SHEET = "Data"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TOP_INSERT_START_ROW = 2
FORMULA_ANCHOR_ROW_INDEX = TOP_INSERT_START_ROW - 1

DATA_ARRAY_FORMULAS = {
    "A2": '=ARRAYFORMULA(IF(E2:E<>"","台北市",""))',
    "B2": '=ARRAYFORMULA(IF(C2:C<>"",LEFT(C2:C, FIND("區",C2)),""))',
    "U2": '=ARRAYFORMULA(IF(E2:E<>"",TO_PURE_NUMBER(LEFT(REGEXREPLACE(RIGHT(F2:F,9),"[^0-9]",""),5)),""))',
    "V2": '=ARRAYFORMULA(IF(E2:E<>"",IF(H2:H<>0,H2:H,(G2:G-P2:P)/I2:I),""))',
    "W2": '=ARRAYFORMULA(IF(E2:E<>"",(G2:G-P2:P)/V2:V))',
    "X2": '=ARRAYFORMULA(IF(E2:E<>"",LEFT(L2:L, FIND("/",L2:L)-1),""))',
    "Y2": '=ARRAYFORMULA(IF(E2:E<>"",RIGHT(L2:L, LEN(L2:L)-FIND("/",L2:L)),""))',
}

VENDOR_HEADERS = [
    "縣市",
    "行政區",
    "建物坐落",
    "棟及號",
    "建案名稱",
    "交易日期",
    "總價(萬元)",
    "單價\n (萬元/坪)",
    "總面積\n (坪)",
    "主建物佔比",
    "型態",
    "樓別/樓高",
    "交易標的",
    "交易筆棟數",
    "建物格局",
    "車位總價\n (萬元)",
    "主要用途",
    "主要建材",
    "解約情形",
    "備註",
    "交易年月",
    "單價",
    "面積",
    "樓層",
    "樓高",
]

WRITABLE_HEADERS = [
    "建物坐落",
    "棟及號",
    "建案名稱",
    "交易日期",
    "總價(萬元)",
    "單價\n (萬元/坪)",
    "總面積\n (坪)",
    "主建物佔比",
    "型態",
    "樓別/樓高",
    "交易標的",
    "交易筆棟數",
    "建物格局",
    "車位總價\n (萬元)",
    "主要用途",
    "主要建材",
    "解約情形",
    "備註",
]

REQUIRED_HEADERS = [
    "建物坐落",
    "建案名稱",
    "交易日期",
    "總價(萬元)",
]


def import_google_api() -> tuple[Any, Any, Any]:
    try:
        import google.auth
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise SystemExit(
            "Google API packages are not installed. Install google-api-python-client "
            "and google-auth, or use the Google Sheets connector with the dry-run payload."
        ) from exc
    return google.auth, service_account, build


def build_sheets_service(credentials_path: str | None) -> Any:
    google_auth, service_account, build = import_google_api()
    if credentials_path:
        credentials = service_account.Credentials.from_service_account_file(
            credentials_path,
            scopes=SCOPES,
        )
    else:
        credentials, _ = google_auth.default(scopes=SCOPES)
    return build("sheets", "v4", credentials=credentials)


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def non_empty(value: Any) -> bool:
    return str(value or "").strip() != ""


def month_value(row: dict[str, str]) -> str:
    value = str(row.get("交易年月", "") or "").strip()
    if value:
        return value
    digits = "".join(ch for ch in str(row.get("交易日期", "")) if ch.isdigit())
    return digits[:5] if len(digits) >= 5 else ""


def has_any_writable_value(row: dict[str, str]) -> bool:
    return any(non_empty(row.get(header)) for header in WRITABLE_HEADERS)


def missing_required_headers(row: dict[str, str]) -> list[str]:
    return [header for header in REQUIRED_HEADERS if not non_empty(row.get(header))]


def vendor_key(row: dict[str, Any]) -> tuple[str, ...]:
    fields = ["縣市", "行政區", "建案名稱", "建物坐落", "棟及號", "交易日期", "總價(萬元)"]
    return tuple(str(row.get(field, "") or "").strip() for field in fields)


def writable_key(row: dict[str, Any]) -> tuple[str, ...]:
    fields = ["建案名稱", "建物坐落", "棟及號", "交易日期", "總價(萬元)"]
    return tuple(str(row.get(field, "") or "").strip() for field in fields)


def valid_payload_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [row for row in rows if has_any_writable_value(row) and not missing_required_headers(row)]


def rows_to_values(rows: list[dict[str, str]]) -> list[list[str]]:
    return [[row.get(header, "") for header in WRITABLE_HEADERS] for row in rows]


def build_report(rows: list[dict[str, str]], input_path: Path, target_start_row: int) -> dict[str, Any]:
    missing_headers = [header for header in WRITABLE_HEADERS if rows and header not in rows[0]]
    candidate_rows = [row for row in rows if has_any_writable_value(row)]
    valid_rows = valid_payload_rows(candidate_rows)
    invalid_rows = []
    for index, row in enumerate(rows, start=2):
        if not has_any_writable_value(row):
            continue
        missing_required = missing_required_headers(row)
        if missing_required:
            invalid_rows.append({"csv_row": index, "missing": missing_required})

    months = sorted({month_value(row) for row in valid_rows if month_value(row)})
    project_counts = Counter(str(row.get("建案名稱", "") or "").strip() for row in valid_rows)
    project_counts.pop("", None)

    target_end_row = target_start_row + len(valid_rows) - 1 if valid_rows else target_start_row
    return {
        "mode": "dry-run",
        "input": str(input_path),
        "source_rows": len(rows),
        "blank_rows_skipped": len(rows) - len(candidate_rows),
        "candidate_rows": len(candidate_rows),
        "valid_payload_rows": len(valid_rows),
        "missing_headers": missing_headers,
        "invalid_required_rows": invalid_rows[:20],
        "invalid_required_row_count": len(invalid_rows),
        "target_range": f"Data!C{target_start_row}:T{target_end_row}",
        "writable_headers": WRITABLE_HEADERS,
        "min_trade_month": months[0] if months else "",
        "max_trade_month": months[-1] if months else "",
        "top_project_names": project_counts.most_common(10),
    }


def write_payload(rows: list[dict[str, str]], output_path: Path) -> None:
    payload = rows_to_values(valid_payload_rows(rows))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps({"range": "Data!C:T", "values": payload}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def sheet_values(service: Any, spreadsheet_id: str, range_name: str) -> list[list[Any]]:
    result = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=range_name, valueRenderOption="FORMATTED_VALUE")
        .execute()
    )
    return result.get("values", [])


def row_dict_from_values(headers: list[str], values: list[Any]) -> dict[str, Any]:
    padded = list(values) + [""] * max(0, len(headers) - len(values))
    return dict(zip(headers, padded[: len(headers)]))


def last_data_row(values: list[list[Any]]) -> int:
    last = 1
    for index, row in enumerate(values, start=1):
        if index == 1:
            continue
        if any(str(cell or "").strip() for cell in row[2:20]):
            last = index
    return last


def cloud_new_rows(service: Any, spreadsheet_id: str, rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], int]:
    sheet_rows = sheet_values(service, spreadsheet_id, f"{DATA_SHEET}!A:Y")
    if not sheet_rows:
        raise SystemExit("Cloud sheet Data!A:Y is empty or unreadable.")

    headers = [str(value or "") for value in sheet_rows[0]]
    if headers[: len(VENDOR_HEADERS)] != VENDOR_HEADERS:
        raise SystemExit("Cloud Data header does not match expected vendor schema.")

    existing_rows = [row_dict_from_values(headers, values) for values in sheet_rows[1:]]
    existing_full_keys = {vendor_key(row) for row in existing_rows}
    existing_writable_keys = {writable_key(row) for row in existing_rows}

    output: list[dict[str, str]] = []
    seen_input_keys: set[tuple[str, ...]] = set()
    for row in valid_payload_rows(rows):
        full_key = vendor_key(row)
        compact_key = writable_key(row)
        if full_key in existing_full_keys or compact_key in existing_writable_keys or compact_key in seen_input_keys:
            continue
        seen_input_keys.add(compact_key)
        output.append(row)

    return output, last_data_row(sheet_rows) + 1


def get_sheet_id(service: Any, spreadsheet_id: str, title: str) -> int:
    spreadsheet = (
        service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, fields="sheets(properties(sheetId,title))")
        .execute()
    )
    for sheet in spreadsheet.get("sheets", []):
        properties = sheet.get("properties", {})
        if properties.get("title") == title:
            return int(properties["sheetId"])
    raise SystemExit(f"Sheet not found: {title}")


def insert_writable_cells_at_top(service: Any, spreadsheet_id: str, row_count: int) -> None:
    if row_count <= 0:
        return
    sheet_id = get_sheet_id(service, spreadsheet_id, DATA_SHEET)
    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={
            "requests": [
                {
                    "insertRange": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": TOP_INSERT_START_ROW - 1,
                            "endRowIndex": TOP_INSERT_START_ROW - 1 + row_count,
                            "startColumnIndex": 2,
                            "endColumnIndex": 20,
                        },
                        "shiftDimension": "ROWS",
                    }
                }
            ]
        },
    ).execute()


def reset_data_array_formulas(service: Any, spreadsheet_id: str) -> None:
    sheet_id = get_sheet_id(service, spreadsheet_id, DATA_SHEET)
    requests = [
        {
            "updateCells": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": FORMULA_ANCHOR_ROW_INDEX,
                    "endRowIndex": FORMULA_ANCHOR_ROW_INDEX + 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": 2,
                },
                "rows": [
                    {
                        "values": [
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["A2"]}},
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["B2"]}},
                        ]
                    }
                ],
                "fields": "userEnteredValue",
            }
        },
        {
            "updateCells": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": FORMULA_ANCHOR_ROW_INDEX,
                    "endRowIndex": FORMULA_ANCHOR_ROW_INDEX + 1,
                    "startColumnIndex": 20,
                    "endColumnIndex": 25,
                },
                "rows": [
                    {
                        "values": [
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["U2"]}},
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["V2"]}},
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["W2"]}},
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["X2"]}},
                            {"userEnteredValue": {"formulaValue": DATA_ARRAY_FORMULAS["Y2"]}},
                        ]
                    }
                ],
                "fields": "userEnteredValue",
            }
        },
    ]
    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": requests},
    ).execute()


def append_rows(service: Any, spreadsheet_id: str, start_row: int, rows: list[dict[str, str]]) -> dict[str, Any]:
    if not rows:
        return {"updatedRows": 0, "updatedRange": f"{DATA_SHEET}!C{start_row}:T{start_row}"}

    end_row = start_row + len(rows) - 1
    range_name = f"{DATA_SHEET}!C{start_row}:T{end_row}"
    body = {"values": rows_to_values(rows)}
    result = (
        service.spreadsheets()
        .values()
        .update(
            spreadsheetId=spreadsheet_id,
            range=range_name,
            valueInputOption="USER_ENTERED",
            body=body,
        )
        .execute()
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare a dry-run report and Data!C:T payload for the vendor Google Sheet."
    )
    parser.add_argument("--input", required=True, help="Vendor-format CSV to inspect.")
    parser.add_argument(
        "--data-dir",
        default=DEFAULT_DATA_DIR,
        help="Folder containing processed CSVs and Google Sheet dry-run payload output.",
    )
    parser.add_argument(
        "--spreadsheet-id",
        default=DEFAULT_SPREADSHEET_ID,
        help="Target Google Sheets spreadsheet ID. Defaults to LVR_VENDOR_SPREADSHEET_ID.",
    )
    parser.add_argument("--credentials", default=None, help="Optional service-account JSON path. Defaults to ADC.")
    parser.add_argument("--target-start-row", type=int, default=TOP_INSERT_START_ROW, help="First row shown in dry-run mode.")
    parser.add_argument(
        "--insert-position",
        choices=["top", "bottom"],
        default="top",
        help="Where to write new rows. top inserts cells in Data!C:T at row 2; bottom writes after the last populated Data row.",
    )
    parser.add_argument(
        "--payload-output",
        default=None,
        help="JSON payload containing Data!C:T values. Defaults to <data-dir>/processed/google_sheet_payload.json.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write valid new rows to Google Sheets after reading the cloud Data sheet for dedupe.",
    )
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = build_parser()
    args = parser.parse_args()

    input_path = Path(args.input)
    data_dir = Path(args.data_dir)
    payload_output = (
        Path(args.payload_output)
        if args.payload_output
        else data_dir / "processed" / "google_sheet_payload.json"
    )
    spreadsheet_id = str(args.spreadsheet_id or "").strip()
    rows = read_rows(input_path)

    if args.apply:
        if not spreadsheet_id:
            raise SystemExit("Missing spreadsheet id. Pass --spreadsheet-id or set LVR_VENDOR_SPREADSHEET_ID.")
        service = build_sheets_service(args.credentials)
        rows_to_append, bottom_start_row = cloud_new_rows(service, spreadsheet_id, rows)
        if args.insert_position == "top":
            start_row = TOP_INSERT_START_ROW
            insert_writable_cells_at_top(service, spreadsheet_id, len(rows_to_append))
        else:
            start_row = bottom_start_row
        result = append_rows(service, spreadsheet_id, start_row, rows_to_append)
        if args.insert_position == "top" and rows_to_append:
            reset_data_array_formulas(service, spreadsheet_id)
        write_payload(rows_to_append, payload_output)
        report = build_report(rows_to_append, input_path, start_row)
        report["mode"] = "apply"
        report["spreadsheet_id"] = spreadsheet_id
        report["insert_position"] = args.insert_position
        report["api_result"] = result
    else:
        report = build_report(rows, input_path, args.target_start_row)
        write_payload(rows, payload_output)
        if spreadsheet_id:
            report["spreadsheet_id"] = spreadsheet_id
        report["insert_position"] = args.insert_position
        if args.insert_position == "top":
            report["write_policy"] = "Dry-run only. Apply mode inserts cells in Data!C:T at row 2, then writes Data!C2:T<n>."

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
