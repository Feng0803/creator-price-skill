from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from city_config import city_config, resolve_city_names, split_city_tokens
from target_config import (
    CityTarget,
    load_city_targets,
    normalize_spreadsheet_id,
    selected_city_targets,
)
from update_google_sheet import (
    DEFAULT_GOOGLE_MAX_RETRIES,
    DEFAULT_GOOGLE_RETRY_BASE_SECONDS,
    DEFAULT_GOOGLE_RETRY_MAX_SECONDS,
    build_sheets_service,
    configure_google_retry,
    target_preflight_report,
)


DEFAULT_DATA_DIR = "house_price/data"
DEFAULT_DRY_RUN_CITY_DELAY_SECONDS = 2.5
DEFAULT_APPLY_CITY_DELAY_SECONDS = 8.0
CONFIGURED_CITY_TOKENS = {"configured", "targets", "已設定", "設定目標"}
BUNDLED_TARGETS_FILE = Path(__file__).resolve().parent.parent / "city-targets-top10.json"
STATE_VERSION = 1
PROCESSOR_VERSION = 2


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
        combined = result.stderr or result.stdout
        if "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in combined:
            tail = (
                "Google ADC lacks the Google Sheets scope. Pass --credentials with a service-account JSON, "
                "or run setup_google_adc.py --login --client-id-file <desktop-oauth-client.json> "
                "--spreadsheet-id <ID>."
            )
        elif "The caller does not have permission" in combined:
            tail = (
                "The authenticated account cannot read this Spreadsheet. Share every selected city Sheet "
                "with the service-account client_email as Editor, or use credentials for an account that has access."
            )
        else:
            tail = "\n".join(combined.splitlines()[-20:])
        raise RuntimeError(f"Command failed with code {result.returncode}. Log: {log_path}\n{tail}")
    return result


def verify_apply_targets(
    args: argparse.Namespace,
    targets: dict[str, CityTarget],
    logs_dir: Path,
) -> None:
    if args.mode != "apply":
        return

    results: list[dict[str, Any]] = []
    try:
        service = build_sheets_service(args.credentials)
        for city, target in targets.items():
            result: dict[str, Any] = {
                "city": city,
                "spreadsheet_id": target.spreadsheet_id,
                "target_sheet": target.sheet,
                "ok": False,
            }
            try:
                preflight_report = target_preflight_report(
                    service,
                    target.spreadsheet_id,
                    target.sheet,
                    city,
                )
                if not preflight_report["header_verified"]:
                    raise RuntimeError("A1:Y1 headers do not match the vendor schema")
                if not preflight_report["formula_verified"]:
                    raise RuntimeError(
                        "formula anchor mismatch: "
                        + ", ".join(preflight_report["formula_mismatches"])
                    )
                result.update(preflight_report)
                result["ok"] = True
            except Exception as exc:
                result["error"] = str(exc)
            results.append(result)
    except (Exception, SystemExit) as exc:
        results.append({"ok": False, "error": str(exc)})

    preflight_path = logs_dir / "city_target_preflight.json"
    write_json(preflight_path, {"mode": args.mode, "targets": results})
    failures = [result for result in results if not result.get("ok")]
    if failures:
        first_target = next(iter(targets.values()))
        failed_cities = ", ".join(str(item.get("city") or "authentication") for item in failures)
        raise RuntimeError(
            f"Apply preflight failed for: {failed_cities}. No city was written. "
            f"Check credentials with {sys.executable} {script_dir() / 'setup_google_adc.py'} "
            f"--spreadsheet-id {first_target.spreadsheet_id}, or share every target sheet with the service account."
        )


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_update_state(path: Path) -> dict[str, Any]:
    payload = load_json(path)
    if not payload:
        return {"version": STATE_VERSION, "processor_version": PROCESSOR_VERSION, "cities": {}}
    if payload.get("version") != STATE_VERSION:
        raise ValueError(f"Unsupported update-state version in {path}: {payload.get('version')}")
    if payload.get("processor_version") != PROCESSOR_VERSION:
        return {
            "version": STATE_VERSION,
            "processor_version": PROCESSOR_VERSION,
            "cities": {},
            "reset_from_processor_version": payload.get("processor_version"),
        }
    if not isinstance(payload.get("cities"), dict):
        raise ValueError(f"Invalid update-state cities object: {path}")
    return payload


def write_update_state(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    write_json(temporary, payload)
    os.replace(temporary, path)


def city_incremental_watermark(
    state: dict[str, Any],
    city_name: str,
    spreadsheet_id: str = "",
) -> str:
    city_state = state.get("cities", {}).get(city_name, {})
    recorded_target = str(city_state.get("spreadsheet_id") or "").strip()
    if spreadsheet_id and recorded_target != spreadsheet_id:
        return ""
    return str(city_state.get("sqlite_first_seen_watermark") or "").strip()


def record_successful_apply(
    state: dict[str, Any],
    city_summary: dict[str, Any],
) -> bool:
    watermark = str(city_summary.get("source_first_seen_watermark") or "").strip()
    if not watermark:
        return False
    city_name = str(city_summary["city"])
    previous = city_incremental_watermark(
        state,
        city_name,
        str(city_summary.get("spreadsheet_id") or ""),
    )
    if previous and watermark < previous:
        raise ValueError(
            f"Refusing to move {city_name} SQLite watermark backwards: {previous} -> {watermark}"
        )
    state.setdefault("cities", {})[city_name] = {
        "sqlite_first_seen_watermark": watermark,
        "source_releases": city_summary.get("source_releases", []),
        "last_successful_apply_at": city_summary.get("finished_at"),
        "spreadsheet_id": city_summary.get("spreadsheet_id"),
    }
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    return True


def run_city(
    *,
    args: argparse.Namespace,
    city_name: str,
    target: CityTarget,
    data_dir: Path,
    logs_dir: Path,
    incremental_first_seen_after: str = "",
) -> dict[str, Any]:
    cfg = city_config(city_name)
    processed_dir = data_dir / "processed"
    code = cfg.city_code.lower()
    city_file_stem = f"{code}_{safe_name(cfg.name)}"

    candidate_merged_csv = processed_dir / f"vendor_data_{city_file_stem}_candidate_merged.csv"
    candidate_csv = processed_dir / f"vendor_data_{city_file_stem}_candidate_rows.csv"
    new_rows_csv = processed_dir / f"vendor_data_{city_file_stem}_new_rows.csv"
    export_report = processed_dir / f"vendor_update_{city_file_stem}_report.json"
    cloud_filter_report = processed_dir / f"{city_file_stem}_cloud_filter_summary.json"
    detail_csv = processed_dir / f"vendor_data_{city_file_stem}_new_rows_with_detail_ratio.csv"
    detail_report = processed_dir / "detail_cache" / f"detail_ratio_{city_file_stem}_report.json"
    payload_json = processed_dir / f"google_sheet_payload_{city_file_stem}.json"
    update_summary = processed_dir / f"{city_file_stem}_update_summary.json"

    city_summary: dict[str, Any] = {
        "city": cfg.name,
        "city_code": cfg.city_code,
        "spreadsheet_id": target.spreadsheet_id,
        "target_sheet": target.sheet,
        "mode": args.mode,
        "status": "running",
        "incremental_first_seen_after": incremental_first_seen_after,
        "incremental_source_filter": bool(incremental_first_seen_after),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        export_command = [
            sys.executable,
            str(script_dir() / "export_vendor_data.py"),
            "--data-dir",
            str(data_dir),
            "--sheet",
            target.sheet,
            "--city-code",
            cfg.city_code,
            "--output",
            str(candidate_merged_csv),
            "--new-output",
            str(candidate_csv),
            "--report-output",
            str(export_report),
            "--skip-workbook-dedupe",
        ]
        if args.trade_month:
            export_command.extend(["--trade-month", args.trade_month])
        if incremental_first_seen_after:
            export_command.extend(["--first-seen-after", incremental_first_seen_after])
        if args.project_aliases:
            export_command.extend(["--project-aliases", args.project_aliases])
        if args.allow_unknown_project_names:
            export_command.append("--allow-unknown-project-names")
        run_command(
            export_command,
            log_path=logs_dir / f"{city_file_stem}_export.log",
        )

        cloud_filter_command = [
            sys.executable,
            str(script_dir() / "filter_cloud_new_rows.py"),
            "--input",
            str(candidate_csv),
            "--output",
            str(new_rows_csv),
            "--report",
            str(cloud_filter_report),
            "--spreadsheet-id",
            target.spreadsheet_id,
            "--target-sheet",
            target.sheet,
            "--city-name",
            cfg.name,
        ]
        if args.credentials:
            cloud_filter_command.extend(["--credentials", args.credentials])
        cloud_filter_command.extend(
            [
                "--google-max-retries",
                str(args.google_max_retries),
                "--google-retry-base-seconds",
                str(args.google_retry_base_seconds),
                "--google-retry-max-seconds",
                str(args.google_retry_max_seconds),
            ]
        )
        run_command(
            cloud_filter_command,
            log_path=logs_dir / f"{city_file_stem}_cloud_filter.log",
        )

        export_info = load_json(export_report)
        for key in (
            "source_first_seen_after",
            "source_first_seen_watermark",
            "source_releases",
            "incremental_source_filter",
            "candidate_lvr_rows",
        ):
            if key in export_info:
                city_summary[key] = export_info[key]

        cloud_filter_info = load_json(cloud_filter_report)
        if int(cloud_filter_info.get("rows_to_insert") or 0) == 0:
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
            target.spreadsheet_id,
            "--target-sheet",
            target.sheet,
            "--city-name",
            cfg.name,
            "--payload-output",
            str(payload_json),
            "--summary-output",
            str(update_summary),
            "--insert-position",
            args.insert_position,
            "--target-start-row",
            str(
                2
                if args.insert_position == "top"
                else int(cloud_filter_info.get("bottom_start_row") or 2)
            ),
            "--pre-deduped",
        ]
        if args.credentials:
            update_command.extend(["--credentials", args.credentials])
        update_command.extend(
            [
                "--google-max-retries",
                str(args.google_max_retries),
                "--google-retry-base-seconds",
                str(args.google_retry_base_seconds),
                "--google-retry-max-seconds",
                str(args.google_retry_max_seconds),
            ]
        )
        if args.mode == "apply":
            update_command.append("--apply")
        run_command(
            update_command,
            log_path=logs_dir / f"{city_file_stem}_update_sheet.log",
        )

        update_info = load_json(update_summary)
        city_summary.update(update_info)
        for key in (
            "local_new_rows",
            "already_exists_in_cloud",
            "exact_cloud_matches",
            "relaxed_cloud_matches",
            "duplicate_input_rows",
            "rows_to_insert",
            "cloud_last_data_row",
            "cloud_dedupe_performed",
            "cloud_dedupe_range",
            "cloud_dedupe_full_read_requests",
            "cloud_dedupe_columns_read",
        ):
            if key in cloud_filter_info:
                city_summary[key] = cloud_filter_info[key]
        if update_info.get("formula_verified") is None:
            city_summary["formula_verified"] = cloud_filter_info.get("formula_verified")
            city_summary["formula_mismatches"] = cloud_filter_info.get("formula_mismatches", [])
        city_summary["export_report"] = str(export_report)
        city_summary["cloud_filter_report"] = str(cloud_filter_report)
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
        "spreadsheet_id": summary.get("spreadsheet_id"),
        "status": summary.get("status"),
        "mode": summary.get("mode"),
        "target_sheet": summary.get("target_sheet"),
        "local_new_rows": summary.get("local_new_rows", summary.get("valid_payload_rows")),
        "incremental_source_filter": summary.get("incremental_source_filter"),
        "source_first_seen_after": summary.get("source_first_seen_after"),
        "source_first_seen_watermark": summary.get("source_first_seen_watermark"),
        "already_exists_in_cloud": summary.get("already_exists_in_cloud"),
        "exact_cloud_matches": summary.get("exact_cloud_matches"),
        "relaxed_cloud_matches": summary.get("relaxed_cloud_matches"),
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
    exact_matches_total = sum(int(item.get("exact_cloud_matches") or 0) for item in compact)
    relaxed_matches_total = sum(int(item.get("relaxed_cloud_matches") or 0) for item in compact)
    failed = [item for item in compact if item.get("status") != "ok"]
    return {
        "mode": args.mode,
        "targets_file": args.targets_file or None,
        "state_file": args.state_file or None,
        "full_history": args.full_history,
        "city_delay_seconds": args.city_delay_seconds,
        "cities_requested": args.cities,
        "city_count": len(compact),
        "ok_count": len(compact) - len(failed),
        "failed_count": len(failed),
        "rows_to_insert_total": rows_to_insert_total,
        "inserted_rows_total": inserted_total,
        "exact_cloud_matches_total": exact_matches_total,
        "relaxed_cloud_matches_total": relaxed_matches_total,
        "summary_output": str(output_path),
        "cities": compact,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run LVR vendor-sheet updates for one or more supported cities.")
    parser.add_argument(
        "--cities",
        nargs="+",
        required=True,
        help="City names, aliases, all, non-taipei, or configured (every city in the bundled or supplied target map).",
    )
    parser.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    parser.add_argument(
        "--targets-file",
        default=os.environ.get("LVR_CITY_TARGETS_FILE", ""),
        help="Override the bundled 21-city map with a JSON mapping to independent spreadsheet IDs.",
    )
    parser.add_argument(
        "--spreadsheet-id",
        default=os.environ.get("LVR_VENDOR_SPREADSHEET_ID", ""),
        help="Legacy direct target for one city. Multi-city runs use the bundled or supplied target map.",
    )
    parser.add_argument("--workbook", default=None, help=argparse.SUPPRESS)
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
        "--full-history",
        action="store_true",
        help="Ignore saved per-city watermarks and audit all SQLite history; cloud A:G dedupe still runs.",
    )
    parser.add_argument(
        "--state-file",
        default="",
        help="Incremental state JSON. Defaults to <data-dir>/processed/batch_update_state.json.",
    )
    parser.add_argument(
        "--city-delay-seconds",
        type=float,
        default=None,
        help="Delay between cities. Defaults: 2.5 seconds for dry-run, 8 seconds for apply.",
    )
    parser.add_argument("--google-max-retries", type=int, default=DEFAULT_GOOGLE_MAX_RETRIES)
    parser.add_argument("--google-retry-base-seconds", type=float, default=DEFAULT_GOOGLE_RETRY_BASE_SECONDS)
    parser.add_argument("--google-retry-max-seconds", type=float, default=DEFAULT_GOOGLE_RETRY_MAX_SECONDS)
    parser.add_argument(
        "--overwrite-detail-ratio",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Replace existing ratio values with QueryPrice official values when available.",
    )
    parser.add_argument("--summary-output", default=None)
    return parser


def resolve_targets(args: argparse.Namespace, city_names: list[str]) -> dict[str, CityTarget]:
    targets_file = str(args.targets_file or "").strip()
    if targets_file:
        targets = load_city_targets(targets_file)
        return selected_city_targets(targets, city_names)

    spreadsheet_id = normalize_spreadsheet_id(args.spreadsheet_id)
    if not spreadsheet_id:
        raise ValueError("Missing city target mapping or --spreadsheet-id.")
    if len(city_names) != 1:
        raise ValueError("A single --spreadsheet-id is only allowed with exactly one city.")
    city = city_names[0]
    return {city: CityTarget(city=city, spreadsheet_id=spreadsheet_id)}


def resolve_city_selection(args: argparse.Namespace) -> tuple[list[str], dict[str, CityTarget]]:
    tokens = split_city_tokens(args.cities)
    configured = [token for token in tokens if token.lower() in CONFIGURED_CITY_TOKENS]
    if not str(args.targets_file or "").strip() and (
        configured or not normalize_spreadsheet_id(args.spreadsheet_id)
    ):
        args.targets_file = str(BUNDLED_TARGETS_FILE)
    if configured:
        if len(tokens) != 1:
            raise ValueError("The configured selector cannot be combined with city names or other selectors.")
        targets_file = str(args.targets_file or "").strip()
        if not targets_file:
            raise ValueError("The configured selector requires a city target mapping.")
        targets = load_city_targets(targets_file)
        if not targets:
            raise ValueError("The configured target file does not contain any cities.")
        return list(targets), targets

    city_names = resolve_city_names(args.cities)
    return city_names, resolve_targets(args, city_names)


def should_stop_after_city(mode: str, city_summary: dict[str, Any]) -> bool:
    return mode == "apply" and city_summary.get("status") != "ok"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = build_parser().parse_args()
    data_dir = Path(args.data_dir).resolve()
    processed_dir = data_dir / "processed"
    logs_dir = processed_dir / "logs"
    summary_output = Path(args.summary_output).resolve() if args.summary_output else processed_dir / "batch_update_summary.json"
    state_path = Path(args.state_file).resolve() if args.state_file else processed_dir / "batch_update_state.json"
    args.state_file = str(state_path)
    if args.city_delay_seconds is None:
        args.city_delay_seconds = (
            DEFAULT_APPLY_CITY_DELAY_SECONDS
            if args.mode == "apply"
            else DEFAULT_DRY_RUN_CITY_DELAY_SECONDS
        )
    if args.city_delay_seconds < 0:
        raise SystemExit("--city-delay-seconds must be non-negative.")
    configure_google_retry(
        args.google_max_retries,
        args.google_retry_base_seconds,
        args.google_retry_max_seconds,
    )
    try:
        update_state = load_update_state(state_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Invalid incremental update state: {exc}") from exc

    try:
        city_names, targets = resolve_city_selection(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Invalid city target configuration: {exc}") from exc

    try:
        verify_apply_targets(args, targets, logs_dir)
    except RuntimeError as exc:
        write_json(
            summary_output,
            {
                "mode": args.mode,
                "targets_file": args.targets_file or None,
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

    city_summaries: list[dict[str, Any]] = []
    for index, city_name in enumerate(city_names):
        incremental_after = ""
        if not args.full_history and not args.trade_month:
            incremental_after = city_incremental_watermark(
                update_state,
                city_name,
                targets[city_name].spreadsheet_id,
            )
        city_summary = run_city(
            args=args,
            city_name=city_name,
            target=targets[city_name],
            data_dir=data_dir,
            logs_dir=logs_dir,
            incremental_first_seen_after=incremental_after,
        )
        city_summaries.append(city_summary)
        if args.mode == "apply" and not args.trade_month and city_summary.get("status") == "ok":
            if record_successful_apply(update_state, city_summary):
                write_update_state(state_path, update_state)
        if should_stop_after_city(args.mode, city_summary):
            break
        if index + 1 < len(city_names) and args.city_delay_seconds:
            time.sleep(args.city_delay_seconds)
    batch_summary = build_batch_summary(args, city_summaries, summary_output)
    write_json(summary_output, batch_summary)
    print(json.dumps(batch_summary, ensure_ascii=False, indent=2))
    return 1 if batch_summary["failed_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
