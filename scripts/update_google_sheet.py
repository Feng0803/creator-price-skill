from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


DEFAULT_DATA_DIR = "house_price/data"
DEFAULT_SPREADSHEET_ID = os.environ.get("LVR_VENDOR_SPREADSHEET_ID", "")
SPREADSHEET_ID = DEFAULT_SPREADSHEET_ID
DEFAULT_DATA_SHEET = "Data"
DEFAULT_CITY_NAME = "台北市"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TOP_INSERT_START_ROW = 2
FORMULA_ANCHOR_ROW_INDEX = TOP_INSERT_START_ROW - 1

DEFAULT_GOOGLE_MAX_RETRIES = 6
DEFAULT_GOOGLE_RETRY_BASE_SECONDS = 2.0
DEFAULT_GOOGLE_RETRY_MAX_SECONDS = 60.0

_google_retry_config = {
    "max_retries": DEFAULT_GOOGLE_MAX_RETRIES,
    "base_seconds": DEFAULT_GOOGLE_RETRY_BASE_SECONDS,
    "max_seconds": DEFAULT_GOOGLE_RETRY_MAX_SECONDS,
}


def configure_google_retry(max_retries: int, base_seconds: float, max_seconds: float) -> None:
    if max_retries < 0:
        raise ValueError("Google API max retries must be at least 0.")
    if base_seconds < 0 or max_seconds < 0:
        raise ValueError("Google API retry delays must be non-negative.")
    if max_seconds < base_seconds:
        raise ValueError("Google API maximum retry delay must be >= base delay.")
    _google_retry_config.update(
        max_retries=max_retries,
        base_seconds=base_seconds,
        max_seconds=max_seconds,
    )


def _http_status(exc: Exception) -> int | None:
    response = getattr(exc, "resp", None)
    status = getattr(response, "status", None)
    if status is None:
        status = getattr(exc, "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def _retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "resp", None)
    if response is None:
        return None
    try:
        value = response.get("retry-after")
    except (AttributeError, TypeError):
        value = None
    try:
        return max(0.0, float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def execute_google_request(request: Any, *, operation: str, idempotent: bool = True) -> Any:
    """Execute a Sheets request with bounded exponential backoff."""
    max_retries = int(_google_retry_config["max_retries"])
    base_seconds = float(_google_retry_config["base_seconds"])
    max_seconds = float(_google_retry_config["max_seconds"])
    for retry_index in range(max_retries + 1):
        try:
            return request.execute()
        except Exception as exc:
            status = _http_status(exc)
            timed_out = isinstance(exc, TimeoutError)
            retryable = (
                status == 429
                or (idempotent and status in {500, 502, 503, 504})
                or (idempotent and timed_out)
            )
            if not retryable or retry_index >= max_retries:
                raise
            retry_after = _retry_after_seconds(exc)
            delay = min(max_seconds, base_seconds * (2**retry_index))
            if retry_after is not None:
                delay = min(max_seconds, max(delay, retry_after))
            elif delay:
                delay = min(max_seconds, delay + random.uniform(0, min(1.0, base_seconds)))
            print(
                f"Google Sheets API {operation} returned "
                f"{'a timeout' if timed_out else f'HTTP {status}'}; "
                f"retry {retry_index + 1}/{max_retries} in {delay:.1f}s.",
                file=sys.stderr,
            )
            time.sleep(delay)

def data_array_formulas(city_name: str) -> dict[str, str]:
    return {
        "A2": f'=ARRAYFORMULA(IF(E2:E<>"","{city_name}",""))',
        "B2": '=ARRAYFORMULA(IF(C2:C<>"",IFERROR(REGEXEXTRACT(C2:C,"^.*?[區市鎮鄉]"),""),""))',
        "U2": '=ARRAYFORMULA(IF(E2:E<>"",TO_PURE_NUMBER(LEFT(REGEXREPLACE(RIGHT(F2:F,9),"[^0-9]",""),5)),""))',
        "V2": '=ARRAYFORMULA(IF(E2:E<>"",IF(H2:H<>0,H2:H,(G2:G-P2:P)/I2:I),""))',
        "W2": '=ARRAYFORMULA(IF(E2:E<>"",(G2:G-P2:P)/V2:V,""))',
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
RATIO_HEADER = WRITABLE_HEADERS[7]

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


def normalized_key_text(value: Any) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def normalized_address_key(value: Any) -> str:
    return "".join(normalized_key_text(value).split()).replace("臺", "台")


def normalized_date_key(value: Any) -> str:
    text = normalized_key_text(value)
    digits = "".join(character for character in text if character.isdigit())
    if len(digits) == 8:
        year = int(digits[:4])
        if year >= 1911:
            year -= 1911
        return f"{year:03d}{digits[4:]}"
    if len(digits) == 7:
        return digits
    return digits.lstrip("0")


def normalized_number_key(value: Any) -> str:
    text = normalized_key_text(value).replace(",", "")
    try:
        return format(Decimal(text).normalize(), "f")
    except (InvalidOperation, ValueError):
        return text


def vendor_key(row: dict[str, Any]) -> tuple[str, ...]:
    return (
        normalized_key_text(row.get("縣市", "")).replace("臺", "台"),
        normalized_key_text(row.get("行政區", "")).replace("臺", "台"),
        normalized_key_text(row.get("建案名稱", "")),
        normalized_address_key(row.get("建物坐落", "")),
        normalized_key_text(row.get("棟及號", "")),
        normalized_date_key(row.get("交易日期", "")),
        normalized_number_key(row.get("總價(萬元)", "")),
    )


def writable_key(row: dict[str, Any]) -> tuple[str, ...]:
    return (
        normalized_key_text(row.get("建案名稱", "")),
        normalized_address_key(row.get("建物坐落", "")),
        normalized_key_text(row.get("棟及號", "")),
        normalized_date_key(row.get("交易日期", "")),
        normalized_number_key(row.get("總價(萬元)", "")),
    )


def stable_transaction_key(row: dict[str, Any]) -> tuple[str, ...]:
    """Return the stable D/F/G portion of the cloud dedupe key."""
    return (
        normalized_key_text(row.get("棟及號", "")),
        normalized_date_key(row.get("交易日期", "")),
        normalized_number_key(row.get("總價(萬元)", "")),
    )


def add_to_transaction_match_index(
    index: dict[tuple[str, ...], tuple[set[str], set[str]]],
    row: dict[str, Any],
) -> None:
    """Index a D/F/G key by normalized C address and E project name."""
    key = stable_transaction_key(row)
    addresses, projects = index.setdefault(key, (set(), set()))
    addresses.add(normalized_address_key(row.get("建物坐落", "")))
    projects.add(normalized_key_text(row.get("建案名稱", "")))


def build_transaction_match_index(
    rows: list[dict[str, Any]],
) -> dict[tuple[str, ...], tuple[set[str], set[str]]]:
    index: dict[tuple[str, ...], tuple[set[str], set[str]]] = {}
    for row in rows:
        add_to_transaction_match_index(index, row)
    return index


def matches_transaction_index(
    row: dict[str, Any],
    index: dict[tuple[str, ...], tuple[set[str], set[str]]],
) -> bool:
    """Match D/F/G when either C address or E project name also agrees."""
    key = stable_transaction_key(row)
    if key not in index:
        return False
    addresses, projects = index[key]
    return (
        normalized_address_key(row.get("建物坐落", "")) in addresses
        or normalized_key_text(row.get("建案名稱", "")) in projects
    )


def valid_payload_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [row for row in rows if has_any_writable_value(row) and not missing_required_headers(row)]


def rows_to_values(rows: list[dict[str, str]]) -> list[list[str]]:
    return [[row.get(header, "") for header in WRITABLE_HEADERS] for row in rows]


def detail_ratio_counts(rows: list[dict[str, str]]) -> dict[str, int]:
    valid_rows = valid_payload_rows(rows)
    filled = sum(1 for row in valid_rows if non_empty(row.get(RATIO_HEADER)))
    return {
        "main_building_ratio_filled": filled,
        "main_building_ratio_blank": len(valid_rows) - filled,
    }


def build_report(rows: list[dict[str, str]], input_path: Path, target_sheet: str, target_start_row: int) -> dict[str, Any]:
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
        "target_sheet": target_sheet,
        "target_range": f"{target_sheet}!C{target_start_row}:T{target_end_row}",
        "writable_headers": WRITABLE_HEADERS,
        "min_trade_month": months[0] if months else "",
        "max_trade_month": months[-1] if months else "",
        "top_project_names": project_counts.most_common(10),
        **detail_ratio_counts(valid_rows),
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_payload(rows: list[dict[str, str]], output_path: Path, target_sheet: str) -> None:
    payload = rows_to_values(valid_payload_rows(rows))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps({"range": f"{target_sheet}!C:T", "values": payload}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def sheet_values(service: Any, spreadsheet_id: str, range_name: str) -> list[list[Any]]:
    request = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=range_name, valueRenderOption="FORMATTED_VALUE")
    )
    result = execute_google_request(request, operation=f"read {range_name}")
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


def cloud_new_rows(
    service: Any,
    spreadsheet_id: str,
    target_sheet: str,
    rows: list[dict[str, str]],
) -> tuple[list[dict[str, str]], int, dict[str, Any]]:
    # Dedupe only needs the seven business-key columns. Avoid transferring the
    # full 25-column data set for every city on every run.
    sheet_rows = sheet_values(service, spreadsheet_id, f"{target_sheet}!A:G")
    if not sheet_rows:
        raise SystemExit(f"Cloud sheet {target_sheet}!A:G is empty or unreadable.")

    headers = [str(value or "") for value in sheet_rows[0]]
    if headers[:7] != VENDOR_HEADERS[:7]:
        raise SystemExit(f"Cloud {target_sheet} header does not match expected vendor schema.")

    existing_rows = [row_dict_from_values(headers, values) for values in sheet_rows[1:]]
    existing_writable_keys = {writable_key(row) for row in existing_rows}
    existing_transaction_index = build_transaction_match_index(existing_rows)

    output: list[dict[str, str]] = []
    seen_input_keys: set[tuple[str, ...]] = set()
    seen_transaction_index: dict[tuple[str, ...], tuple[set[str], set[str]]] = {}
    already_exists = 0
    exact_cloud_matches = 0
    relaxed_cloud_matches = 0
    duplicate_input_rows = 0
    valid_rows = valid_payload_rows(rows)
    for row in valid_rows:
        compact_key = writable_key(row)
        if compact_key in existing_writable_keys:
            already_exists += 1
            exact_cloud_matches += 1
            continue
        if matches_transaction_index(row, existing_transaction_index):
            already_exists += 1
            relaxed_cloud_matches += 1
            continue
        if compact_key in seen_input_keys or matches_transaction_index(row, seen_transaction_index):
            duplicate_input_rows += 1
            continue
        seen_input_keys.add(compact_key)
        add_to_transaction_match_index(seen_transaction_index, row)
        output.append(row)

    cloud_last_data_row = last_data_row(sheet_rows)
    stats = {
        "local_new_rows": len(valid_rows),
        "already_exists_in_cloud": already_exists,
        "exact_cloud_matches": exact_cloud_matches,
        "relaxed_cloud_matches": relaxed_cloud_matches,
        "duplicate_input_rows": duplicate_input_rows,
        "rows_to_insert": len(output),
        "cloud_last_data_row": cloud_last_data_row,
    }
    return output, cloud_last_data_row + 1, stats


def get_sheet_id(service: Any, spreadsheet_id: str, title: str) -> int:
    request = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        fields="sheets(properties(sheetId,title))",
    )
    spreadsheet = execute_google_request(request, operation=f"find sheet {title}")
    for sheet in spreadsheet.get("sheets", []):
        properties = sheet.get("properties", {})
        if properties.get("title") == title:
            return int(properties["sheetId"])
    raise SystemExit(f"Sheet not found: {title}")


def insert_writable_cells_at_top(service: Any, spreadsheet_id: str, target_sheet: str, row_count: int) -> None:
    if row_count <= 0:
        return
    sheet_id = get_sheet_id(service, spreadsheet_id, target_sheet)
    request = service.spreadsheets().batchUpdate(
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
    )
    execute_google_request(
        request,
        operation=f"insert {row_count} writable rows into {target_sheet}",
        idempotent=False,
    )


def reset_data_array_formulas(service: Any, spreadsheet_id: str, target_sheet: str, city_name: str) -> None:
    sheet_id = get_sheet_id(service, spreadsheet_id, target_sheet)
    formulas = data_array_formulas(city_name)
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
                            {"userEnteredValue": {"formulaValue": formulas["A2"]}},
                            {"userEnteredValue": {"formulaValue": formulas["B2"]}},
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
                            {"userEnteredValue": {"formulaValue": formulas["U2"]}},
                            {"userEnteredValue": {"formulaValue": formulas["V2"]}},
                            {"userEnteredValue": {"formulaValue": formulas["W2"]}},
                            {"userEnteredValue": {"formulaValue": formulas["X2"]}},
                            {"userEnteredValue": {"formulaValue": formulas["Y2"]}},
                        ]
                    }
                ],
                "fields": "userEnteredValue",
            }
        },
    ]
    request = service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": requests},
    )
    execute_google_request(request, operation=f"reset formulas in {target_sheet}")


def formula_anchor_report(service: Any, spreadsheet_id: str, target_sheet: str, city_name: str) -> dict[str, Any]:
    expected = data_array_formulas(city_name)
    request = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        ranges=[f"{target_sheet}!A2:B2", f"{target_sheet}!U2:Y2"],
        includeGridData=True,
        fields="sheets(data(rowData(values(userEnteredValue))))",
    )
    spreadsheet = execute_google_request(request, operation=f"verify formulas in {target_sheet}")
    cells = ["A2", "B2", "U2", "V2", "W2", "X2", "Y2"]
    actual: dict[str, str] = {}
    index = 0
    for sheet in spreadsheet.get("sheets", []):
        for data in sheet.get("data", []):
            row_data = data.get("rowData", [])
            if not row_data:
                continue
            for value in row_data[0].get("values", []):
                if index < len(cells):
                    actual[cells[index]] = value.get("userEnteredValue", {}).get("formulaValue", "")
                index += 1
    mismatched = [cell for cell, formula in expected.items() if actual.get(cell) != formula]
    return {
        "formula_verified": not mismatched,
        "formula_mismatches": mismatched,
    }


def target_preflight_report(
    service: Any,
    spreadsheet_id: str,
    target_sheet: str,
    city_name: str,
) -> dict[str, Any]:
    """Validate headers and formula anchors with one Sheets read request."""
    request = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        ranges=[f"{target_sheet}!A1:Y2"],
        includeGridData=True,
        fields="sheets(data(rowData(values(formattedValue,userEnteredValue))))",
    )
    spreadsheet = execute_google_request(request, operation=f"preflight {target_sheet}")
    sheets = spreadsheet.get("sheets", [])
    data = sheets[0].get("data", []) if sheets else []
    row_data = data[0].get("rowData", []) if data else []
    header_cells = row_data[0].get("values", []) if row_data else []
    formula_cells = row_data[1].get("values", []) if len(row_data) > 1 else []

    headers = [str(cell.get("formattedValue", "") or "") for cell in header_cells]
    header_verified = headers[: len(VENDOR_HEADERS)] == VENDOR_HEADERS
    expected = data_array_formulas(city_name)
    formula_columns = {"A2": 0, "B2": 1, "U2": 20, "V2": 21, "W2": 22, "X2": 23, "Y2": 24}
    actual = {
        cell: (
            formula_cells[index].get("userEnteredValue", {}).get("formulaValue", "")
            if index < len(formula_cells)
            else ""
        )
        for cell, index in formula_columns.items()
    }
    mismatched = [cell for cell, formula in expected.items() if actual.get(cell) != formula]
    return {
        "header_verified": header_verified,
        "header_mismatches": [] if header_verified else ["Data!A1:Y1"],
        "formula_verified": not mismatched,
        "formula_mismatches": mismatched,
        "preflight_read_requests": 1,
    }


def readback_report(
    service: Any,
    spreadsheet_id: str,
    target_sheet: str,
    start_row: int,
    row_count: int,
) -> dict[str, Any]:
    if row_count <= 0:
        return {
            "first_inserted_row_has_data": False,
            "last_inserted_row_has_data": False,
        }
    end_row = start_row + row_count - 1
    ranges = [
        f"{target_sheet}!C{start_row}:T{start_row}",
        f"{target_sheet}!C{end_row}:T{end_row}",
    ]
    request = service.spreadsheets().values().batchGet(
        spreadsheetId=spreadsheet_id,
        ranges=ranges,
        valueRenderOption="FORMATTED_VALUE",
    )
    result = execute_google_request(request, operation=f"read back inserted rows in {target_sheet}")
    value_ranges = result.get("valueRanges", [])
    first = value_ranges[0].get("values", []) if value_ranges else []
    last = value_ranges[1].get("values", []) if len(value_ranges) > 1 else first
    return {
        "first_inserted_row_has_data": bool(first and any(str(cell or "").strip() for cell in first[0])),
        "last_inserted_row_has_data": bool(last and any(str(cell or "").strip() for cell in last[0])),
    }


def append_rows(service: Any, spreadsheet_id: str, target_sheet: str, start_row: int, rows: list[dict[str, str]]) -> dict[str, Any]:
    if not rows:
        return {"updatedRows": 0, "updatedRange": f"{target_sheet}!C{start_row}:T{start_row}"}

    end_row = start_row + len(rows) - 1
    range_name = f"{target_sheet}!C{start_row}:T{end_row}"
    body = {"values": rows_to_values(rows)}
    request = (
        service.spreadsheets()
        .values()
        .update(
            spreadsheetId=spreadsheet_id,
            range=range_name,
            valueInputOption="USER_ENTERED",
            body=body,
        )
    )
    return execute_google_request(request, operation=f"write {range_name}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare a dry-run report and target detail-tab C:T payload for the vendor Google Sheet."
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
    parser.add_argument(
        "--target-sheet",
        default=DEFAULT_DATA_SHEET,
        help="Target detail tab. Independent city spreadsheets use Data.",
    )
    parser.add_argument(
        "--city-name",
        default=DEFAULT_CITY_NAME,
        help="City name written by the A-column array formula on the target sheet.",
    )
    parser.add_argument("--credentials", default=None, help="Optional service-account JSON path. Defaults to ADC.")
    parser.add_argument("--target-start-row", type=int, default=TOP_INSERT_START_ROW, help="First row shown in dry-run mode.")
    parser.add_argument(
        "--insert-position",
        choices=["top", "bottom"],
        default="top",
        help="Where to write new rows. top inserts cells in the target sheet C:T at row 2; bottom writes after the last populated target row.",
    )
    parser.add_argument(
        "--payload-output",
        default=None,
        help="JSON payload containing Data!C:T values. Defaults to <data-dir>/processed/google_sheet_payload.json.",
    )
    parser.add_argument(
        "--summary-output",
        default=None,
        help="Compact JSON report output. Defaults to <data-dir>/processed/google_sheet_update_summary.json.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write valid new rows; normally performs cloud dedupe unless --pre-deduped is set.",
    )
    parser.add_argument(
        "--pre-deduped",
        action="store_true",
        help="Trust that the input was just filtered against this target's A:G; skip a second full dedupe read.",
    )
    parser.add_argument("--google-max-retries", type=int, default=DEFAULT_GOOGLE_MAX_RETRIES)
    parser.add_argument("--google-retry-base-seconds", type=float, default=DEFAULT_GOOGLE_RETRY_BASE_SECONDS)
    parser.add_argument("--google-retry-max-seconds", type=float, default=DEFAULT_GOOGLE_RETRY_MAX_SECONDS)
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = build_parser()
    args = parser.parse_args()
    configure_google_retry(
        args.google_max_retries,
        args.google_retry_base_seconds,
        args.google_retry_max_seconds,
    )

    input_path = Path(args.input)
    data_dir = Path(args.data_dir)
    payload_output = (
        Path(args.payload_output)
        if args.payload_output
        else data_dir / "processed" / "google_sheet_payload.json"
    )
    summary_output = (
        Path(args.summary_output)
        if args.summary_output
        else data_dir / "processed" / "google_sheet_update_summary.json"
    )
    spreadsheet_id = str(args.spreadsheet_id or "").strip()
    target_sheet = str(args.target_sheet or "").strip()
    city_name = str(args.city_name or "").strip()
    rows = read_rows(input_path)
    if not target_sheet:
        raise SystemExit("Missing target sheet. Pass --target-sheet.")
    if not city_name:
        raise SystemExit("Missing city name. Pass --city-name.")

    if args.apply:
        if not spreadsheet_id:
            raise SystemExit("Missing spreadsheet id. Pass --spreadsheet-id or set LVR_VENDOR_SPREADSHEET_ID.")
        service = build_sheets_service(args.credentials)
        if args.pre_deduped:
            rows_to_append = valid_payload_rows(rows)
            bottom_start_row = args.target_start_row
            cloud_stats = {
                "local_new_rows": len(rows_to_append),
                "already_exists_in_cloud": None,
                "rows_to_insert": len(rows_to_append),
                "cloud_dedupe_performed": False,
                "pre_deduped_input": True,
            }
        else:
            rows_to_append, bottom_start_row, cloud_stats = cloud_new_rows(
                service, spreadsheet_id, target_sheet, rows
            )
            cloud_stats["cloud_dedupe_performed"] = True
            cloud_stats["pre_deduped_input"] = False
        if args.insert_position == "top":
            start_row = TOP_INSERT_START_ROW
            insert_writable_cells_at_top(service, spreadsheet_id, target_sheet, len(rows_to_append))
        else:
            start_row = bottom_start_row
        result = append_rows(service, spreadsheet_id, target_sheet, start_row, rows_to_append)
        if args.insert_position == "top" and rows_to_append:
            reset_data_array_formulas(service, spreadsheet_id, target_sheet, city_name)
        write_payload(rows_to_append, payload_output, target_sheet)
        report = build_report(rows_to_append, input_path, target_sheet, start_row)
        report["mode"] = "apply"
        report["spreadsheet_id"] = spreadsheet_id
        report["city_name"] = city_name
        report["insert_position"] = args.insert_position
        report.update(cloud_stats)
        report["inserted_rows"] = len(rows_to_append)
        report["target_start_row"] = start_row
        report.update(formula_anchor_report(service, spreadsheet_id, target_sheet, city_name))
        report.update(readback_report(service, spreadsheet_id, target_sheet, start_row, len(rows_to_append)))
        report["api_result"] = result
    else:
        report = build_report(rows, input_path, target_sheet, args.target_start_row)
        report["cloud_dedupe_performed"] = False
        rows_for_payload = valid_payload_rows(rows)
        if args.pre_deduped:
            report["pre_deduped_input"] = True
            report["local_new_rows"] = len(rows_for_payload)
            report["already_exists_in_cloud"] = None
            report["rows_to_insert"] = len(rows_for_payload)
            report["formula_verified"] = None
            start_row = args.target_start_row
            target_end_row = start_row + len(rows_for_payload) - 1 if rows_for_payload else start_row
            report["target_start_row"] = start_row
            report["target_range"] = f"{target_sheet}!C{start_row}:T{target_end_row}"
            if spreadsheet_id:
                report["spreadsheet_id"] = spreadsheet_id
        elif spreadsheet_id:
            service = build_sheets_service(args.credentials)
            rows_for_payload, bottom_start_row, cloud_stats = cloud_new_rows(
                service, spreadsheet_id, target_sheet, rows
            )
            report.update(cloud_stats)
            report["cloud_dedupe_performed"] = True
            report["bottom_start_row"] = bottom_start_row
            start_row = TOP_INSERT_START_ROW if args.insert_position == "top" else bottom_start_row
            target_end_row = start_row + len(rows_for_payload) - 1 if rows_for_payload else start_row
            report["target_start_row"] = start_row
            report["target_range"] = f"{target_sheet}!C{start_row}:T{target_end_row}"
            report.update(formula_anchor_report(service, spreadsheet_id, target_sheet, city_name))
            report["spreadsheet_id"] = spreadsheet_id
            report["pre_deduped_input"] = False
        else:
            report["local_new_rows"] = report["valid_payload_rows"]
            report["already_exists_in_cloud"] = None
            report["rows_to_insert"] = report["valid_payload_rows"]
            report["formula_verified"] = None
            report["pre_deduped_input"] = False
        write_payload(rows_for_payload, payload_output, target_sheet)
        report["city_name"] = city_name
        report["insert_position"] = args.insert_position
        report["inserted_rows"] = 0
        if args.insert_position == "top":
            report["write_policy"] = f"Dry-run only. Apply mode inserts cells in {target_sheet}!C:T at row 2, then writes {target_sheet}!C2:T<n>."

    write_json(summary_output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.apply and not report.get("formula_verified"):
        return 2
    if args.apply and report.get("inserted_rows") and not (
        report.get("first_inserted_row_has_data") and report.get("last_inserted_row_has_data")
    ):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
