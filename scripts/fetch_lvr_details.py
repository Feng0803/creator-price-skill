from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from lvr_detail_client import (
    CITY_CODE_BY_CITY_NAME,
    DEFAULT_PROJECT_ALIAS_PATH,
    MoiQueryPriceClient,
    TOWN_CODE_BY_CITY_AND_NAME,
    find_detail_match,
    load_project_name_aliases,
    make_sale_query_payload,
    parse_vendor_roc_date,
    row_month,
)


DEFAULT_DATA_DIR = "house_price/data"
RATIO_HEADER = "主建物佔比"


def read_csv(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def load_cache(path: Path) -> dict[str, list[dict[str, Any]]]:
    if not path.exists():
        return {}
    cache = json.loads(path.read_text(encoding="utf-8"))
    return migrate_legacy_cache_keys(cache)


def cache_row_identity(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def merge_cache_rows(
    primary_rows: list[dict[str, Any]],
    extra_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged = list(primary_rows)
    seen = {cache_row_identity(row) for row in merged}
    for row in extra_rows:
        identity = cache_row_identity(row)
        if identity not in seen:
            merged.append(row)
            seen.add(identity)
    return merged


def migrate_legacy_cache_keys(cache: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    for cache_key, rows in list(cache.items()):
        parts = cache_key.split("|")
        if len(parts) != 4:
            continue
        town_code, roc_year, roc_month, ptype = parts
        if not town_code or not town_code[0].isalpha() or not town_code[1:].isdigit():
            continue
        migrated_key = "|".join((town_code[0], town_code, roc_year, roc_month, ptype))
        cache[migrated_key] = merge_cache_rows(cache.get(migrated_key, []), rows)
    return cache


def save_cache(path: Path, cache: dict[str, list[dict[str, Any]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def group_key(
    row: dict[str, Any],
    town_codes: dict[str, dict[str, str]] | None = None,
) -> tuple[str, str, str, str] | None:
    city_name = str(row.get("縣市", "") or "").strip()
    city_code = CITY_CODE_BY_CITY_NAME.get(city_name)
    district = str(row.get("行政區", "") or "").strip()
    town_map = town_codes if town_codes is not None else TOWN_CODE_BY_CITY_AND_NAME
    town_code = town_map.get(city_code or "", {}).get(district)
    month = row_month(row.get("交易年月") or row.get("交易日期"))
    if not city_code or not town_code or not month:
        return None
    roc_year, roc_month = month
    return city_code, town_code, roc_year, str(int(roc_month))


def date_key(value: Any) -> tuple[int, int, int] | None:
    normalized = parse_vendor_roc_date(value)
    parts = normalized.split("/")
    if len(parts) != 3:
        return None
    try:
        return int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return None


def max_date_text(values: list[tuple[int, int, int]]) -> str:
    if not values:
        return ""
    year, month, day = max(values)
    return f"{year:03d}/{month:02d}/{day:02d}"


def source_date_keys(rows: list[dict[str, Any]]) -> list[tuple[int, int, int]]:
    return [
        key
        for key in (date_key(row.get("交易日期") or row.get("交易年月")) for row in rows)
        if key is not None
    ]


def api_date_keys(rows: list[dict[str, Any]]) -> list[tuple[int, int, int]]:
    return [key for key in (date_key(row.get("e")) for row in rows) if key is not None]


def cached_rows_cover_source_dates(
    cached_rows: list[dict[str, Any]],
    source_rows: list[dict[str, Any]],
) -> bool:
    source_dates = source_date_keys(source_rows)
    if not source_dates:
        return True

    cached_dates = api_date_keys(cached_rows)
    if not cached_dates:
        return False

    return max(cached_dates) >= max(source_dates)


def query_group(
    *,
    client: MoiQueryPriceClient,
    cache: dict[str, list[dict[str, Any]]],
    key: tuple[str, str, str, str],
    source_rows: list[dict[str, Any]],
    ptype: str,
    refresh: bool,
    sleep_seconds: float,
) -> tuple[list[dict[str, Any]], str]:
    cache_key = "|".join(key + (ptype,))
    cached_rows = cache.get(cache_key)
    if refresh:
        cache_status = "forced_refresh"
    elif cached_rows is None:
        cache_status = "miss"
    elif not cached_rows_cover_source_dates(cached_rows, source_rows):
        cache_status = "stale_date_range"
    else:
        return cached_rows, "hit"

    city_code, town_code, roc_year, roc_month = key
    payload = make_sale_query_payload(
        city_code=city_code,
        town_code=town_code,
        roc_year=roc_year,
        start_month=roc_month,
        ptype=ptype,
    )
    rows = client.query_price(payload)
    cache[cache_key] = rows
    if sleep_seconds > 0:
        time.sleep(sleep_seconds)
    return rows, cache_status


def run(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    processed_dir = data_dir / "processed"
    detail_cache_dir = processed_dir / "detail_cache"
    input_path = Path(args.input) if args.input else processed_dir / "vendor_data_new_rows.csv"
    output_path = (
        Path(args.output)
        if args.output
        else processed_dir / "vendor_data_new_rows_with_detail_ratio.csv"
    )
    cache_path = Path(args.cache) if args.cache else detail_cache_dir / "query_price_cache.json"
    report_path = Path(args.report) if args.report else detail_cache_dir / "detail_ratio_report.json"
    project_alias_path = Path(args.project_aliases) if args.project_aliases else DEFAULT_PROJECT_ALIAS_PATH
    project_name_aliases = load_project_name_aliases(project_alias_path)

    fieldnames, rows = read_csv(input_path)
    if RATIO_HEADER not in fieldnames:
        raise ValueError(f"Input CSV is missing {RATIO_HEADER!r}: {input_path}")

    cache = load_cache(cache_path)
    client = MoiQueryPriceClient(timeout=args.timeout)
    client.warm_up()

    selected_city_codes = sorted(
        {
            CITY_CODE_BY_CITY_NAME.get(str(row.get("縣市", "") or "").strip(), "")
            for row in rows
        }
        - {""}
    )
    town_codes = {
        city_code: client.town_codes(city_code)
        for city_code in selected_city_codes
    }
    grouped: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    skipped_no_group: list[dict[str, Any]] = []
    for row in rows:
        key = group_key(row, town_codes)
        if key is None:
            skipped_no_group.append(row)
            continue
        grouped[key].append(row)

    updated = 0
    already_had_ratio = 0
    unmatched: list[dict[str, Any]] = []
    query_counts: dict[str, int] = {}
    cache_statuses: dict[str, str] = {}
    source_max_dates: dict[str, str] = {}
    api_max_dates: dict[str, str] = {}

    for key, source_rows in sorted(grouped.items()):
        group_label = "|".join(key)
        api_rows, cache_status = query_group(
            client=client,
            cache=cache,
            key=key,
            source_rows=source_rows,
            ptype=args.ptype,
            refresh=args.refresh,
            sleep_seconds=args.sleep,
        )
        query_counts[group_label] = len(api_rows)
        cache_statuses[group_label] = cache_status
        source_max_dates[group_label] = max_date_text(source_date_keys(source_rows))
        api_max_dates[group_label] = max_date_text(api_date_keys(api_rows))
        for row in source_rows:
            if str(row.get(RATIO_HEADER, "") or "").strip() and not args.overwrite:
                already_had_ratio += 1
                continue
            if args.overwrite:
                row[RATIO_HEADER] = ""
            match = find_detail_match(row, api_rows, project_name_aliases)
            if not match:
                unmatched.append(row)
                continue
            row[RATIO_HEADER] = match.ratio
            updated += 1

    save_cache(cache_path, cache)
    write_csv(output_path, fieldnames, rows)

    report = {
        "input": str(input_path),
        "output": str(output_path),
        "cache": str(cache_path),
        "project_alias_path": str(project_alias_path),
        "rows": len(rows),
        "groups_queried": len(grouped),
        "query_counts": query_counts,
        "cache_statuses": cache_statuses,
        "source_max_dates": source_max_dates,
        "api_max_dates": api_max_dates,
        "updated_with_official_detail_ratio": updated,
        "already_had_ratio_skipped": already_had_ratio,
        "unmatched": len(unmatched),
        "skipped_no_group": len(skipped_no_group),
        "town_codes_loaded_for": selected_city_codes,
        "unmatched_samples": [
            {
                "建案名稱": row.get("建案名稱", ""),
                "棟及號": row.get("棟及號", ""),
                "交易日期": row.get("交易日期", ""),
                "總價(萬元)": row.get("總價(萬元)", ""),
                "總面積": row.get("總面積\n (坪)", ""),
            }
            for row in unmatched[:20]
        ],
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Rows: {len(rows)}")
    print(f"Groups queried: {len(grouped)}")
    print(f"Cache statuses: {dict(sorted(cache_statuses.items()))}")
    print(f"Updated with official detail ratio: {updated}")
    print(f"Already had ratio skipped: {already_had_ratio}")
    print(f"Unmatched: {len(unmatched)}")
    print(f"Output CSV: {output_path}")
    print(f"Report JSON: {report_path}")
    return 0 if not unmatched else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fill vendor CSV 主建物佔比 from MOI QueryPrice official bs values.")
    parser.add_argument(
        "--data-dir",
        default=DEFAULT_DATA_DIR,
        help="Folder containing processed CSVs and detail cache. Defaults to house_price/data.",
    )
    parser.add_argument("--input", default=None)
    parser.add_argument("--output", default=None)
    parser.add_argument("--cache", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument(
        "--project-aliases",
        default="",
        help="JSON mapping of official project names to corrected names. Defaults to references/project-name-aliases.json.",
    )
    parser.add_argument(
        "--ptype",
        default="1,2,3,4,6,7",
        help="MOI sale ptype. The website default broad sale filter gives the best pre-sale match coverage.",
    )
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--sleep", type=float, default=1.0)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing ratio values in the input CSV.")
    return parser


def main() -> int:
    parser = build_parser()
    try:
        return run(parser.parse_args())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
