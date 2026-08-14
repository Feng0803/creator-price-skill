from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from city_config import city_config, resolve_city_names


DEFAULT_DATA_DIR = "house_price/data"
DEFAULT_VENDOR_WORKBOOK = "vendor.xlsx"


def script_dir() -> Path:
    return Path(__file__).resolve().parent


def repo_root() -> Path:
    return script_dir().parent


def safe_name(value: str) -> str:
    return value.encode("unicode_escape").decode("ascii").replace("\\u", "u").replace("\\", "_")


def run_command(
    command: list[str],
    *,
    log_path: Path,
    allowed_return_codes: set[int] | None = None,
) -> subprocess.CompletedProcess[str]:
    allowed = allowed_return_codes or {0}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    result = subprocess.run(
        command,
        cwd=repo_root(),
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    log_path.write_text(
        "\n".join(
            [
                "$ " + " ".join(command),
                "",
                "[stdout]",
                result.stdout,
                "",
                "[stderr]",
                result.stderr,
                "",
                f"[returncode] {result.returncode}",
            ]
        ),
        encoding="utf-8",
    )
    if result.returncode not in allowed:
        tail = "\n".join((result.stderr or result.stdout).splitlines()[-20:])
        raise RuntimeError(f"Command failed with code {result.returncode}. Log: {log_path}\n{tail}")
    return result


def verify_apply_credentials(args: argparse.Namespace, logs_dir: Path) -> None:
    if args.mode != "apply" or args.credentials:
        return
    result = run_command(
        [
            sys.executable,
            str(script_dir() / "setup_google_adc.py"),
            "--spreadsheet-id",
            args.spreadsheet_id,
        ],
        log_path=logs_dir / "setup_google_adc_preflight.log",
        allowed_return_codes={0, 1, 2},
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        payload = {"ok": False, "raw_stdout": result.stdout}
    if payload.get("ok"):
        return
    raise RuntimeError(
        "Local ADC is not ready for apply mode. Run: "
        f"{sys.executable} {script_dir() / 'setup_google_adc.py'} --login --spreadsheet-id {args.spreadsheet_id}. "
        "For headless terminals, add --no-launch-browser. "
        "Alternatively pass --credentials C:\\path\\to\\service-account.json."
    )


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def resolve_workbook(args: argparse.Namespace, data_dir: Path) -> Path:
    value = args.workbook or os.environ.get("LVR_VENDOR_WORKBOOK")
    return Path(value).resolve() if value else data_dir / DEFAULT_VENDOR_WORKBOOK


def run_city(
    *,
    args: argparse.Namespace,
    city_name: str,
    data_dir: Path,
    workbook: Path,
    logs_dir: Path,
) -> dict[str, Any]:
    cfg = city_config(city_name)
    processed_dir = data_dir / "processed"
    code = cfg.city_code.lower()
    city_file_stem = f"{code}_{safe_name(cfg.name)}"

    merged_csv = processed_dir / f"vendor_data_{city_file_stem}_merged.csv"
    new_rows_csv = processed_dir / f"vendor_data_{city_file_stem}_new_rows.csv"
    export_report = processed_dir / f"vendor_update_{city_file_stem}_report.json"
    detail_csv = processed_dir / f"vendor_data_{city_file_stem}_new_rows_with_detail_ratio.csv"
    detail_report = processed_dir / "detail_cache" / f"detail_ratio_{city_file_stem}_report.json"
    payload_json = processed_dir / f"google_sheet_payload_{city_file_stem}.json"
    update_summary = processed_dir / f"{city_file_stem}_update_summary.json"

    city_summary: dict[str, Any] = {
        "city": cfg.name,
        "city_code": cfg.city_code,
        "target_sheet": cfg.sheet,
        "mode": args.mode,
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        export_command = [
            sys.executable,
            str(script_dir() / "export_vendor_data.py"),
            "--data-dir",
            str(data_dir),
            "--workbook",
            str(workbook),
            "--sheet",
            cfg.sheet,
            "--city-code",
            cfg.city_code,
            "--output",
            str(merged_csv),
            "--new-output",
            str(new_rows_csv),
            "--report-output",
            str(export_report),
        ]
        if args.trade_month:
            export_command.extend(["--trade-month", args.trade_month])
        if args.project_aliases:
            export_command.extend(["--project-aliases", args.project_aliases])
        if args.allow_unknown_project_names:
            export_command.append("--allow-unknown-project-names")
        run_command(
            export_command,
            log_path=logs_dir / f"{city_file_stem}_export.log",
        )

        export_info = load_json(export_report)
        if int(export_info.get("new_rows") or 0) == 0:
            detail_csv.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(new_rows_csv, detail_csv)
            write_json(
                detail_report,
                {
                    "input": str(new_rows_csv),
                    "output": str(detail_csv),
                    "rows": 0,
                    "groups_queried": 0,
                    "updated_with_official_detail_ratio": 0,
                    "unmatched": 0,
                    "skipped": "no_new_rows",
                },
            )
        else:
            detail_command = [
                sys.executable,
                str(script_dir() / "fetch_lvr_details.py"),
                "--data-dir",
                str(data_dir),
                "--input",
                str(new_rows_csv),
                "--output",
                str(detail_csv),
                "--report",
                str(detail_report),
            ]
            if args.overwrite_detail_ratio:
                detail_command.append("--overwrite")
            if args.refresh_details:
                detail_command.append("--refresh")
            if args.project_aliases:
                detail_command.extend(["--project-aliases", args.project_aliases])
            run_command(
                detail_command,
                log_path=logs_dir / f"{city_file_stem}_detail_ratio.log",
                allowed_return_codes={0, 2},
            )

        update_command = [
            sys.executable,
            str(script_dir() / "update_google_sheet.py"),
            "--data-dir",
            str(data_dir),
            "--input",
            str(detail_csv),
            "--spreadsheet-id",
            args.spreadsheet_id,
            "--target-sheet",
            cfg.sheet,
            "--city-name",
            cfg.name,
            "--payload-output",
            str(payload_json),
            "--summary-output",
            str(update_summary),
            "--insert-position",
            args.insert_position,
        ]
        if args.credentials:
            update_command.extend(["--credentials", args.credentials])
        if args.mode == "apply":
            update_command.append("--apply")
        run_command(
            update_command,
            log_path=logs_dir / f"{city_file_stem}_update_sheet.log",
        )

        city_summary.update(load_json(update_summary))
        city_summary["export_report"] = str(export_report)
        city_summary["detail_report"] = str(detail_report)
        city_summary["update_summary"] = str(update_summary)
        city_summary["status"] = "ok"
    except Exception as exc:
        city_summary["status"] = "failed"
        city_summary["error"] = str(exc)

    city_summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    write_json(update_summary, city_summary)
    return city_summary


def compact_city_summary(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "city": summary.get("city") or summary.get("city_name"),
        "status": summary.get("status"),
        "mode": summary.get("mode"),
        "target_sheet": summary.get("target_sheet"),
        "local_new_rows": summary.get("local_new_rows", summary.get("valid_payload_rows")),
        "already_exists_in_cloud": summary.get("already_exists_in_cloud"),
        "rows_to_insert": summary.get("rows_to_insert"),
        "inserted_rows": summary.get("inserted_rows"),
        "target_range": summary.get("target_range"),
        "formula_verified": summary.get("formula_verified"),
        "main_building_ratio_filled": summary.get("main_building_ratio_filled"),
        "main_building_ratio_blank": summary.get("main_building_ratio_blank"),
        "error": summary.get("error"),
    }


def build_batch_summary(args: argparse.Namespace, city_summaries: list[dict[str, Any]], output_path: Path) -> dict[str, Any]:
    compact = [compact_city_summary(summary) for summary in city_summaries]
    inserted_total = sum(int(item.get("inserted_rows") or 0) for item in compact)
    rows_to_insert_total = sum(int(item.get("rows_to_insert") or 0) for item in compact)
    failed = [item for item in compact if item.get("status") != "ok"]
    return {
        "mode": args.mode,
        "spreadsheet_id": args.spreadsheet_id,
        "cities_requested": args.cities,
        "city_count": len(compact),
        "ok_count": len(compact) - len(failed),
        "failed_count": len(failed),
        "rows_to_insert_total": rows_to_insert_total,
        "inserted_rows_total": inserted_total,
        "summary_output": str(output_path),
        "cities": compact,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run LVR vendor-sheet updates for one or more supported cities.")
    parser.add_argument("--cities", nargs="+", required=True, help="City names, aliases, all, or non-taipei.")
    parser.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    parser.add_argument("--spreadsheet-id", default=os.environ.get("LVR_VENDOR_SPREADSHEET_ID", ""))
    parser.add_argument("--workbook", default=None)
    parser.add_argument("--credentials", default=None)
    parser.add_argument("--insert-position", choices=["top", "bottom"], default="top")
    parser.add_argument("--skip-fetch", action="store_true", help="Reuse existing local LVR SQLite data.")
    parser.add_argument(
        "--trade-month",
        default="",
        help="Optional ROC trade month filter such as 11505. When set, only this trade month is exported.",
    )
    parser.add_argument(
        "--project-aliases",
        default="",
        help="JSON mapping of official project names to corrected names. Defaults to references/project-name-aliases.json.",
    )
    parser.add_argument(
        "--allow-unknown-project-names",
        action="store_true",
        help="Allow project names containing '?' to pass through without an alias. Default is to stop and ask.",
    )
    parser.add_argument("--refresh-details", action="store_true", help="Force QueryPrice cache refresh.")
    parser.add_argument(
        "--overwrite-detail-ratio",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Replace existing ratio values with QueryPrice official values when available.",
    )
    parser.add_argument("--summary-output", default=None)
    parser.add_argument(
        "--sync-local-after-apply",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="After a fully successful apply, export and validate the cloud workbook into --workbook. Default: enabled.",
    )
    parser.add_argument(
        "--workbook-backup-dir",
        default=None,
        help="Backup folder used before replacing the local workbook after apply.",
    )
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = build_parser().parse_args()
    data_dir = Path(args.data_dir).resolve()
    processed_dir = data_dir / "processed"
    logs_dir = processed_dir / "logs"
    summary_output = Path(args.summary_output).resolve() if args.summary_output else processed_dir / "batch_update_summary.json"

    if not str(args.spreadsheet_id or "").strip():
        raise SystemExit("Missing --spreadsheet-id or LVR_VENDOR_SPREADSHEET_ID.")
    args.spreadsheet_id = str(args.spreadsheet_id).strip()

    city_names = resolve_city_names(args.cities)
    workbook = resolve_workbook(args, data_dir)
    if not workbook.exists():
        raise SystemExit(f"Vendor workbook not found: {workbook}")

    try:
        verify_apply_credentials(args, logs_dir)
    except RuntimeError as exc:
        write_json(
            summary_output,
            {
                "mode": args.mode,
                "spreadsheet_id": args.spreadsheet_id,
                "status": "failed",
                "failed_at": datetime.now(timezone.utc).isoformat(),
                "error": str(exc),
            },
        )
        raise SystemExit(str(exc)) from exc

    if not args.skip_fetch:
        run_command(
            [
                sys.executable,
                str(script_dir() / "fetch_lvr_land.py"),
                "--data-dir",
                str(data_dir),
                "current",
            ],
            log_path=logs_dir / "fetch_lvr_land_current.log",
        )

    city_summaries = [
        run_city(args=args, city_name=city_name, data_dir=data_dir, workbook=workbook, logs_dir=logs_dir)
        for city_name in city_names
    ]
    batch_summary = build_batch_summary(args, city_summaries, summary_output)
    local_sync: dict[str, Any] = {
        "status": "not_requested",
        "workbook": str(workbook),
    }
    if args.mode == "apply" and args.sync_local_after_apply:
        if batch_summary["failed_count"]:
            local_sync["status"] = "skipped_city_failures"
        else:
            sync_summary = processed_dir / "vendor_workbook_sync_summary.json"
            sync_command = [
                sys.executable,
                str(script_dir() / "sync_vendor_workbook.py"),
                "--spreadsheet-id",
                args.spreadsheet_id,
                "--workbook",
                str(workbook),
                "--summary-output",
                str(sync_summary),
            ]
            if args.credentials:
                sync_command.extend(["--credentials", args.credentials])
            if args.workbook_backup_dir:
                sync_command.extend(["--backup-dir", args.workbook_backup_dir])
            try:
                run_command(
                    sync_command,
                    log_path=logs_dir / "sync_vendor_workbook.log",
                )
                local_sync = load_json(sync_summary)
            except Exception as exc:
                failed_sync = load_json(sync_summary)
                local_sync = {
                    "status": "failed",
                    "workbook": str(workbook),
                    "error": str(exc),
                }
                if failed_sync.get("status") == "failed":
                    local_sync.update(failed_sync)

    batch_summary["local_workbook_sync"] = local_sync
    batch_summary["status"] = (
        "ok"
        if batch_summary["failed_count"] == 0 and local_sync.get("status") != "failed"
        else "failed"
    )
    write_json(summary_output, batch_summary)
    print(json.dumps(batch_summary, ensure_ascii=False, indent=2))
    return 1 if batch_summary["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
