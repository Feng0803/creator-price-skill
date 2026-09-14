from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from export_vendor_data import load_project_name_aliases, transform_record
from fetch_lvr_land import iter_records
from update_google_sheet import build_sheets_service, get_sheet_id, sheet_values


DEFAULT_DATA_DIR = "house_price/data"
START_ROW = 2
START_COLUMN_INDEX = 2
END_COLUMN_INDEX = 20
KEY_COLUMN_COUNT = 5
TAIPEI_CITY_CODE = "A"
PRE_SALE_KIND = {"b"}


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_cell(value: Any) -> str:
    return str(value if value is not None else "").strip()


def normalize_row(values: list[Any], width: int) -> list[str]:
    padded = list(values) + [""] * max(0, width - len(values))
    return [normalize_cell(value) for value in padded[:width]]


def update_summary_files(processed_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in processed_dir.glob("*_update_summary.json")
        if path.name != "batch_update_summary.json" and not path.name.startswith("test_")
    )


def payload_path_for_summary(processed_dir: Path, summary_path: Path) -> Path:
    stem = summary_path.name.removesuffix("_update_summary.json")
    return processed_dir / f"google_sheet_payload_{stem}.json"


def collect_targets(
    processed_dir: Path,
    spreadsheet_id: str | None,
    *,
    include_dry_run: bool,
    target_sheets: set[str],
) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    for summary_path in update_summary_files(processed_dir):
        summary = read_json(summary_path)
        mode = summary.get("mode")
        if summary.get("status") != "ok":
            continue
        if mode != "apply" and not (include_dry_run and mode == "dry-run"):
            continue
        target_sheet = str(summary.get("target_sheet") or "").strip()
        if target_sheets and target_sheet not in target_sheets:
            continue
        inserted_rows = int(summary.get("inserted_rows") or 0)
        if include_dry_run and mode == "dry-run":
            inserted_rows = int(summary.get("rows_to_insert") or summary.get("valid_payload_rows") or 0)
        if inserted_rows <= 0:
            continue
        target_spreadsheet_id = str(spreadsheet_id or summary.get("spreadsheet_id") or "").strip()
        payload_path = payload_path_for_summary(processed_dir, summary_path)
        if not target_sheet or not target_spreadsheet_id:
            raise ValueError(f"Missing target sheet or spreadsheet id in {summary_path}")
        if not payload_path.exists():
            raise FileNotFoundError(f"Missing payload for {summary_path.name}: {payload_path}")
        payload = read_json(payload_path)
        values = payload.get("values")
        if not isinstance(values, list):
            raise ValueError(f"Payload values must be a list: {payload_path}")
        if len(values) != inserted_rows:
            raise ValueError(
                f"Payload row count does not match inserted_rows for {target_sheet}: "
                f"{len(values)} != {inserted_rows}"
            )
        targets.append(
            {
                "city": summary.get("city") or summary.get("city_name"),
                "source_mode": mode,
                "spreadsheet_id": target_spreadsheet_id,
                "target_sheet": target_sheet,
                "inserted_rows": inserted_rows,
                "target_range": f"{target_sheet}!C{START_ROW}:T{START_ROW + inserted_rows - 1}",
                "summary_path": str(summary_path),
                "payload_path": str(payload_path),
                "payload_values": values,
            }
        )
    return targets


def validate_target(service: Any, target: dict[str, Any]) -> dict[str, Any]:
    row_count = int(target["inserted_rows"])
    width = END_COLUMN_INDEX - START_COLUMN_INDEX
    range_name = str(target["target_range"])
    cloud_rows = sheet_values(service, str(target["spreadsheet_id"]), range_name)
    payload_rows = target["payload_values"]

    mismatches: list[dict[str, Any]] = []
    for index, payload_row in enumerate(payload_rows):
        cloud_row = cloud_rows[index] if index < len(cloud_rows) else []
        expected = normalize_row(payload_row, width)
        actual = normalize_row(cloud_row, width)
        if expected[:KEY_COLUMN_COUNT] != actual[:KEY_COLUMN_COUNT]:
            mismatches.append(
                {
                    "relative_row": index + 1,
                    "sheet_row": START_ROW + index,
                    "expected_key": expected[:KEY_COLUMN_COUNT],
                    "actual_key": actual[:KEY_COLUMN_COUNT],
                }
            )
            if len(mismatches) >= 10:
                break

    return {
        "city": target["city"],
        "target_sheet": target["target_sheet"],
        "target_range": range_name,
        "rows_to_delete": row_count,
        "cloud_rows_read": len(cloud_rows),
        "validated": not mismatches and len(cloud_rows) >= row_count,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
    }


def delete_writable_cells(service: Any, spreadsheet_id: str, target_sheet: str, row_count: int) -> None:
    sheet_id = get_sheet_id(service, spreadsheet_id, target_sheet)
    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={
            "requests": [
                {
                    "deleteRange": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": START_ROW - 1,
                            "endRowIndex": START_ROW - 1 + row_count,
                            "startColumnIndex": START_COLUMN_INDEX,
                            "endColumnIndex": END_COLUMN_INDEX,
                        },
                        "shiftDimension": "ROWS",
                    }
                }
            ]
        },
    ).execute()


def writable_key_from_values(values: list[Any]) -> tuple[str, ...]:
    return tuple(normalize_cell(value) for value in normalize_row(values, KEY_COLUMN_COUNT))


def build_local_raw_keys(data_dir: Path, city_code: str) -> set[tuple[str, ...]]:
    raw_dir = data_dir / "raw"
    keys: set[tuple[str, ...]] = set()
    project_aliases = load_project_name_aliases()
    raw_dirs = sorted(path for path in raw_dir.glob("current_*") if path.is_dir())
    for source_dir in raw_dirs:
        for record in iter_records(source_dir, PRE_SALE_KIND):
            if record.get("_縣市代碼") != city_code:
                continue
            raw_row = transform_record(record, {})
            corrected_row = transform_record(record, project_aliases)
            for row in (raw_row, corrected_row):
                keys.add(
                    (
                        normalize_cell(row.get("建物坐落")),
                        normalize_cell(row.get("棟及號")),
                        normalize_cell(row.get("建案名稱")),
                        normalize_cell(row.get("交易日期")),
                        normalize_cell(row.get("總價(萬元)")),
                    )
                )
    return keys


def validate_local_raw_top(
    service: Any,
    *,
    data_dir: Path,
    spreadsheet_id: str,
    target_sheet: str,
    city_code: str,
    max_scan_rows: int,
) -> dict[str, Any]:
    local_keys = build_local_raw_keys(data_dir, city_code)
    range_name = f"{target_sheet}!C{START_ROW}:T{START_ROW + max_scan_rows - 1}"
    cloud_rows = sheet_values(service, spreadsheet_id, range_name)
    matched = 0
    first_nonmatch: dict[str, Any] | None = None
    for index, row in enumerate(cloud_rows):
        key = writable_key_from_values(row)
        if not any(key):
            break
        if key not in local_keys:
            first_nonmatch = {
                "relative_row": index + 1,
                "sheet_row": START_ROW + index,
                "actual_key": list(key),
            }
            break
        matched += 1
    return {
        "city": "台北市" if city_code == TAIPEI_CITY_CODE else city_code,
        "target_sheet": target_sheet,
        "target_range": f"{target_sheet}!C{START_ROW}:T{START_ROW + matched - 1}" if matched else "",
        "rows_to_delete": matched,
        "cloud_rows_read": len(cloud_rows),
        "local_raw_key_count": len(local_keys),
        "validated": matched > 0,
        "first_nonmatch": first_nonmatch,
    }


def run(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir).resolve()
    processed_dir = data_dir / "processed"
    summary_output = Path(args.summary_output) if args.summary_output else processed_dir / "delete_cloud_inserted_rows_summary.json"
    if args.match_local_raw_top:
        if not str(args.spreadsheet_id or "").strip():
            raise ValueError("Missing --spreadsheet-id for --match-local-raw-top.")
        service = build_sheets_service(args.credentials)
        target_sheet = args.target_sheets[0] if args.target_sheets else "Data"
        validation = validate_local_raw_top(
            service,
            data_dir=data_dir,
            spreadsheet_id=str(args.spreadsheet_id).strip(),
            target_sheet=target_sheet,
            city_code=args.city_code,
            max_scan_rows=args.max_scan_rows,
        )
        report = {
            "mode": "apply" if args.apply else "dry-run",
            "spreadsheet_id": str(args.spreadsheet_id).strip(),
            "target_count": 1,
            "validated_count": 1 if validation["validated"] else 0,
            "invalid_count": 0 if validation["validated"] else 1,
            "rows_to_delete_total": validation["rows_to_delete"] if validation["validated"] else 0,
            "targets": [validation],
            "applied": False,
        }
        if not validation["validated"]:
            report["error"] = "No local raw rows matched the top cloud range. Nothing was deleted."
            write_json(summary_output, report)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 2
        if args.apply:
            delete_writable_cells(
                service,
                str(args.spreadsheet_id).strip(),
                target_sheet,
                int(validation["rows_to_delete"]),
            )
            report["applied"] = True
            report["deleted_rows_total"] = int(validation["rows_to_delete"])
        write_json(summary_output, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    target_sheets = {str(value).strip() for value in args.target_sheets if str(value).strip()}
    targets = collect_targets(
        processed_dir,
        args.spreadsheet_id,
        include_dry_run=args.include_dry_run,
        target_sheets=target_sheets,
    )
    if not targets:
        raise ValueError(f"No apply-mode inserted rows found under {processed_dir}")

    service = build_sheets_service(args.credentials)
    validation = [validate_target(service, target) for target in targets]
    invalid = [item for item in validation if not item["validated"]]
    total_rows = sum(int(item["rows_to_delete"]) for item in validation if item["validated"])

    report: dict[str, Any] = {
        "mode": "apply" if args.apply else "dry-run",
        "spreadsheet_id": args.spreadsheet_id or targets[0]["spreadsheet_id"],
        "target_count": len(targets),
        "validated_count": len(validation) - len(invalid),
        "invalid_count": len(invalid),
        "rows_to_delete_total": total_rows,
        "targets": validation,
        "applied": False,
    }

    if invalid:
        report["error"] = "At least one target range does not match the local payload. Nothing was deleted."
        write_json(summary_output, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    if args.apply:
        for target in targets:
            delete_writable_cells(
                service,
                str(target["spreadsheet_id"]),
                str(target["target_sheet"]),
                int(target["inserted_rows"]),
            )
        report["applied"] = True
        report["deleted_rows_total"] = total_rows

    write_json(summary_output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Delete previously inserted pre-sale payload rows from independent city Google Sheets."
    )
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    parser.add_argument("--spreadsheet-id", default=os.environ.get("LVR_VENDOR_SPREADSHEET_ID", ""))
    parser.add_argument("--credentials", default=None)
    parser.add_argument("--summary-output", default=None)
    parser.add_argument(
        "--target-sheets",
        nargs="*",
        default=[],
        help="Legacy tab filter; independent city spreadsheets normally all use Data.",
    )
    parser.add_argument("--city-code", default=TAIPEI_CITY_CODE)
    parser.add_argument("--max-scan-rows", type=int, default=2000)
    parser.add_argument(
        "--match-local-raw-top",
        action="store_true",
        help="Validate the top cloud C:T rows against local raw current_* records, then optionally delete them.",
    )
    parser.add_argument(
        "--include-dry-run",
        action="store_true",
        help="Allow validated dry-run payloads to be deleted. Use only when the cloud range is verified first.",
    )
    parser.add_argument("--apply", action="store_true", help="Actually delete validated C:T cell ranges.")
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        return run(build_parser().parse_args())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
