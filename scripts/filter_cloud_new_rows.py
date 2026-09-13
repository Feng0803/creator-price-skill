from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from update_google_sheet import (
    DEFAULT_GOOGLE_MAX_RETRIES,
    DEFAULT_GOOGLE_RETRY_BASE_SECONDS,
    DEFAULT_GOOGLE_RETRY_MAX_SECONDS,
    VENDOR_HEADERS,
    build_sheets_service,
    cloud_new_rows,
    configure_google_retry,
    formula_anchor_report,
    read_rows,
)


def write_rows(rows: list[dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=VENDOR_HEADERS)
        writer.writeheader()
        writer.writerows({header: row.get(header, "") for header in VENDOR_HEADERS} for row in rows)


def run(args: argparse.Namespace) -> int:
    configure_google_retry(
        args.google_max_retries,
        args.google_retry_base_seconds,
        args.google_retry_max_seconds,
    )
    input_path = Path(args.input)
    output_path = Path(args.output)
    report_path = Path(args.report)
    rows = read_rows(input_path)
    service = build_sheets_service(args.credentials)
    new_rows, bottom_start_row, stats = cloud_new_rows(
        service,
        args.spreadsheet_id,
        args.target_sheet,
        rows,
    )
    formula_report = formula_anchor_report(
        service,
        args.spreadsheet_id,
        args.target_sheet,
        args.city_name,
    )
    if not formula_report["formula_verified"]:
        mismatches = ", ".join(formula_report["formula_mismatches"])
        raise RuntimeError(f"Formula anchors do not match {args.city_name}: {mismatches}")

    write_rows(new_rows, output_path)
    report = {
        "city": args.city_name,
        "spreadsheet_id": args.spreadsheet_id,
        "target_sheet": args.target_sheet,
        "cloud_dedupe_performed": True,
        "cloud_dedupe_range": f"{args.target_sheet}!A:G",
        "cloud_dedupe_full_read_requests": 1,
        "cloud_dedupe_columns_read": 7,
        "input": str(input_path),
        "output": str(output_path),
        "bottom_start_row": bottom_start_row,
        **stats,
        **formula_report,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Filter one city's candidate rows against its independent cloud Data sheet."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--spreadsheet-id", required=True)
    parser.add_argument("--target-sheet", default="Data")
    parser.add_argument("--city-name", required=True)
    parser.add_argument("--credentials", default=None)
    parser.add_argument("--google-max-retries", type=int, default=DEFAULT_GOOGLE_MAX_RETRIES)
    parser.add_argument("--google-retry-base-seconds", type=float, default=DEFAULT_GOOGLE_RETRY_BASE_SECONDS)
    parser.add_argument("--google-retry-max-seconds", type=float, default=DEFAULT_GOOGLE_RETRY_MAX_SECONDS)
    return parser


def main() -> int:
    return run(build_parser().parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
