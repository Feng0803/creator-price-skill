from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

import openpyxl


DEFAULT_DATA_DIR = "house_price/data"
DEFAULT_VENDOR_WORKBOOK = "vendor.xlsx"
SQM_PER_PING = 3.305785
AREA_HEADER = "總面積\n (坪)"
RATIO_HEADER = "主建物佔比"
PROJECT_HEADER = "建案名稱"
UNIT_HEADER = "棟及號"
MAIN_BUILDING_AREA_FIELDS = [
    "主建物面積",
    "主建物面積平方公尺",
    "主建物移轉面積平方公尺",
    "_主建物面積平方公尺",
]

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

CITY_NAME_BY_CODE = {
    "A": "台北市",
    "B": "台中市",
    "C": "基隆市",
    "D": "台南市",
    "E": "高雄市",
    "F": "新北市",
    "G": "宜蘭縣",
    "H": "桃園市",
    "I": "嘉義市",
    "J": "新竹縣",
    "K": "苗栗縣",
    "M": "南投縣",
    "N": "彰化縣",
    "O": "新竹市",
    "P": "雲林縣",
    "Q": "嘉義縣",
    "T": "屏東縣",
    "U": "花蓮縣",
    "V": "台東縣",
    "W": "金門縣",
    "X": "澎湖縣",
    "Z": "連江縣",
}

CITY_NAME_VARIANTS = (
    "臺北市",
    "台北市",
    "新北市",
    "桃園市",
    "新竹市",
    "新竹縣",
    "基隆市",
    "宜蘭縣",
    "嘉義市",
    "苗栗縣",
    "南投縣",
    "彰化縣",
    "雲林縣",
    "嘉義縣",
    "屏東縣",
    "花蓮縣",
    "臺東縣",
    "台東縣",
    "金門縣",
    "澎湖縣",
    "連江縣",
    "臺中市",
    "台中市",
    "臺南市",
    "台南市",
    "高雄市",
)

PROJECT_NAME_ALIASES = {
    "吉祥?如藝": "吉祥・如藝",
    "崧?": "崧喆",
    "衡?": "衡岄",
}


class ProjectAliasError(RuntimeError):
    pass


def default_alias_path() -> Path:
    return Path(__file__).resolve().parent.parent / "references" / "project-name-aliases.json"


def load_project_name_aliases(path: Path | None = None) -> dict[str, str]:
    aliases = dict(PROJECT_NAME_ALIASES)
    alias_path = path or default_alias_path()
    if alias_path.exists():
        loaded = json.loads(alias_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Project alias file must contain a JSON object: {alias_path}")
        aliases.update({str(key): str(value) for key, value in loaded.items()})
    return aliases


def as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def round_or_blank(value: float | None, digits: int = 2) -> float | str:
    if value is None:
        return ""
    if digits == 0:
        return int(round(value))
    return round(value, digits)


def roc_date(value: str) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 7:
        return f"0{digits[:3]}/{digits[3:5]}/{digits[5:7]}"
    if len(digits) == 6:
        return f"0{digits[:2]}/{digits[2:4]}/{digits[4:6]}"
    return str(value or "")


def roc_month(value: str) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) >= 5:
        return digits[:5]
    return ""


CHINESE_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def chinese_number_to_int(text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if "十" in text:
        left, right = text.split("十", 1)
        tens = CHINESE_DIGITS.get(left, 1 if left == "" else None)
        ones = CHINESE_DIGITS.get(right, 0 if right == "" else None)
        if tens is not None and ones is not None:
            return tens * 10 + ones
    return CHINESE_DIGITS.get(text)


def parse_floor(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if "地下" in raw:
        return "-" + re.sub(r"\D", "", raw)
    match = re.search(r"([一二三四五六七八九十\d]+)層", raw)
    if match:
        number = chinese_number_to_int(match.group(1))
        return str(number) if number is not None else match.group(1)
    digits = re.search(r"\d+", raw)
    return digits.group(0) if digits else raw


def normalize_address(value: str) -> str:
    address = str(value or "").strip()
    for city in CITY_NAME_VARIANTS:
        if address.startswith(city):
            return address[len(city) :]
    return address


def building_layout(record: dict[str, Any]) -> str:
    room = record.get("建物現況格局-房", "")
    hall = record.get("建物現況格局-廳", "")
    bath = record.get("建物現況格局-衛", "")
    if room == hall == bath == "":
        return ""
    return f"{room}房{hall}廳{bath}衛"


def normalize_unit_pattern(value: Any) -> str:
    unit = str(value or "").strip()
    unit = re.sub(r"\d+F", "F", unit, flags=re.IGNORECASE)
    unit = re.sub(r"\d+樓", "樓", unit)
    return unit


def rounded_ratio(value: float | None) -> float | str:
    return round_or_blank(value, 4)


def main_building_ratio_from_record(record: dict[str, Any], building_area_sqm: float | None) -> float | str:
    if not building_area_sqm:
        return ""
    for field in MAIN_BUILDING_AREA_FIELDS:
        main_area_sqm = as_float(record.get(field))
        if main_area_sqm is not None:
            return rounded_ratio(main_area_sqm / building_area_sqm)
    return ""


def vendor_key(row: dict[str, Any]) -> tuple[str, ...]:
    fields = ["縣市", "行政區", "建案名稱", "建物坐落", "棟及號", "交易日期", "總價(萬元)"]
    return tuple(str(row.get(field, "") or "").strip() for field in fields)


def transform_record(record: dict[str, Any], project_name_aliases: dict[str, str]) -> dict[str, Any]:
    total_10k = (as_float(record.get("總價元")) or 0) / 10000
    parking_10k = (as_float(record.get("車位總價元")) or 0) / 10000
    unit_price = as_float(record.get("單價元平方公尺"))
    unit_10k_per_ping = unit_price * SQM_PER_PING / 10000 if unit_price else None
    total_area_ping = None
    building_area_sqm = as_float(record.get("建物移轉總面積平方公尺"))
    if building_area_sqm is not None:
        total_area_ping = building_area_sqm / SQM_PER_PING
    net_area = None
    if unit_10k_per_ping:
        net_area = (total_10k - parking_10k) / unit_10k_per_ping

    floor = parse_floor(record.get("移轉層次", ""))
    total_floor = parse_floor(record.get("總樓層數", ""))
    floor_pair = f"{floor}/{total_floor}" if floor or total_floor else ""
    city = CITY_NAME_BY_CODE.get(record.get("_縣市代碼", ""), record.get("_縣市", ""))
    project_name = str(record.get("建案名稱", "") or "")
    project_name = project_name_aliases.get(project_name, project_name)
    unit = str(record.get("棟及號", "") or "")
    main_building_ratio = main_building_ratio_from_record(record, building_area_sqm)

    return {
        "縣市": city,
        "行政區": record.get("鄉鎮市區", ""),
        "建物坐落": normalize_address(record.get("土地位置建物門牌", "")),
        "棟及號": unit,
        "建案名稱": project_name,
        "交易日期": roc_date(record.get("交易年月日", "")),
        "總價(萬元)": round_or_blank(total_10k, 0),
        "單價\n (萬元/坪)": round_or_blank(unit_10k_per_ping),
        "總面積\n (坪)": round_or_blank(total_area_ping),
        "主建物佔比": main_building_ratio,
        "型態": record.get("建物型態", ""),
        "樓別/樓高": floor_pair,
        "交易標的": record.get("交易標的", ""),
        "交易筆棟數": record.get("交易筆棟數", ""),
        "建物格局": building_layout(record),
        "車位總價\n (萬元)": round_or_blank(parking_10k, 0) if parking_10k else "",
        "主要用途": record.get("主要用途", ""),
        "主要建材": record.get("主要建材", ""),
        "解約情形": record.get("解約情形", ""),
        "備註": record.get("備註", ""),
        "交易年月": roc_month(record.get("交易年月日", "")),
        "單價": round_or_blank(unit_10k_per_ping),
        "面積": round_or_blank(net_area),
        "樓層": floor,
        "樓高": total_floor,
    }


def load_existing_rows(workbook_path: Path, sheet_name: str) -> list[dict[str, Any]]:
    workbook = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
    if sheet_name not in workbook.sheetnames:
        print(f"Vendor workbook sheet not found, treating existing rows as empty: {sheet_name}")
        return []
    worksheet = workbook[sheet_name]
    rows = worksheet.iter_rows(values_only=True)
    headers = [str(value) if value is not None else "" for value in next(rows)]
    header_count = len(VENDOR_HEADERS)
    output: list[dict[str, Any]] = []
    for values in rows:
        row = dict(zip(headers[:header_count], values[:header_count]))
        if any(row.get(header) not in (None, "") for header in VENDOR_HEADERS):
            output.append({header: row.get(header, "") for header in VENDOR_HEADERS})
    return output


def load_lvr_records(
    db_path: Path,
    city_code: str,
    kind_code: str,
    first_seen_after: str = "",
) -> list[dict[str, Any]]:
    connection = sqlite3.connect(db_path)
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_transactions_city_type_first_seen
        ON transactions (city_code, data_type, first_seen_at)
        """
    )
    query = """
        SELECT raw_json, first_seen_at, source_release
        FROM transactions
        WHERE city_code = ? AND data_type = ?
    """
    parameters: list[str] = [city_code, "預售屋" if kind_code == "b" else "買賣"]
    if first_seen_after:
        query += " AND first_seen_at > ?"
        parameters.append(first_seen_after)
    query += " ORDER BY first_seen_at, row_hash"
    try:
        rows = connection.execute(query, parameters).fetchall()
    finally:
        connection.close()

    records: list[dict[str, Any]] = []
    for raw_json, first_seen_at, source_release in rows:
        record = json.loads(raw_json)
        record["_first_seen_at"] = first_seen_at
        record["_source_release"] = source_release
        records.append(record)
    return records


def write_rows(rows: list[dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=VENDOR_HEADERS)
        writer.writeheader()
        writer.writerows(rows)


def trade_month(row: dict[str, Any]) -> str:
    value = str(row.get("交易年月", "") or "").strip()
    if value:
        return value
    return roc_month(str(row.get("交易日期", "") or ""))


def project_names_requiring_alias(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    samples: dict[str, dict[str, Any]] = {}
    for row in rows:
        project_name = str(row.get(PROJECT_HEADER, "") or "").strip()
        if "?" not in project_name:
            continue
        counts[project_name] = counts.get(project_name, 0) + 1
        samples.setdefault(
            project_name,
            {
                "建案名稱": project_name,
                "縣市": row.get("縣市", ""),
                "行政區": row.get("行政區", ""),
                "建物坐落": row.get("建物坐落", ""),
                "棟及號": row.get("棟及號", ""),
                "交易日期": row.get("交易日期", ""),
                "總價(萬元)": row.get("總價(萬元)", ""),
            },
        )
    return [
        {
            "official_name": name,
            "count": counts[name],
            "sample": samples[name],
        }
        for name in sorted(counts)
    ]


def write_report(
    *,
    existing_rows: list[dict[str, Any]],
    transformed_rows: list[dict[str, Any]],
    new_rows: list[dict[str, Any]],
    trade_month_filter: str,
    source_first_seen_after: str,
    source_first_seen_watermark: str,
    source_releases: list[str],
    project_alias_path: Path,
    unresolved_project_names: list[dict[str, Any]],
    merged_output_path: Path,
    new_output_path: Path,
    output_path: Path,
) -> None:
    months = sorted({trade_month(row) for row in new_rows if trade_month(row)})
    project_counts: dict[str, int] = {}
    for row in new_rows:
        project_name = str(row.get("建案名稱", "") or "").strip()
        if project_name:
            project_counts[project_name] = project_counts.get(project_name, 0) + 1

    report = {
        "existing_rows": len(existing_rows),
        "candidate_lvr_rows": len(transformed_rows),
        "new_rows": len(new_rows),
        "merged_rows": len(existing_rows) + len(new_rows),
        "trade_month_filter": trade_month_filter,
        "source_first_seen_after": source_first_seen_after,
        "source_first_seen_watermark": source_first_seen_watermark,
        "source_releases": source_releases,
        "incremental_source_filter": bool(source_first_seen_after),
        "project_alias_path": str(project_alias_path),
        "unresolved_project_names": unresolved_project_names,
        "unresolved_project_name_count": len(unresolved_project_names),
        "new_rows_with_main_building_ratio": sum(1 for row in new_rows if row.get(RATIO_HEADER) not in (None, "")),
        "new_rows_missing_main_building_ratio": sum(1 for row in new_rows if row.get(RATIO_HEADER) in (None, "")),
        "new_rows_output": str(new_output_path),
        "merged_output": str(merged_output_path),
        "min_trade_month": months[0] if months else "",
        "max_trade_month": months[-1] if months else "",
        "top_project_names": sorted(project_counts.items(), key=lambda item: item[1], reverse=True)[:10],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def run(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    processed_dir = data_dir / "processed"
    workbook_value = args.workbook or os.environ.get("LVR_VENDOR_WORKBOOK")
    workbook_path = Path(workbook_value) if workbook_value else data_dir / DEFAULT_VENDOR_WORKBOOK
    db_path = Path(args.db) if args.db else data_dir / "lvr_land.sqlite3"
    output_path = Path(args.output) if args.output else processed_dir / "vendor_data_merged.csv"
    new_output_path = Path(args.new_output) if args.new_output else processed_dir / "vendor_data_new_rows.csv"
    report_output_path = (
        Path(args.report_output)
        if args.report_output
        else processed_dir / "vendor_update_report.json"
    )

    if not args.skip_workbook_dedupe and not workbook_path.exists():
        raise FileNotFoundError(
            f"Vendor workbook not found: {workbook_path}. "
            "Pass --workbook or set LVR_VENDOR_WORKBOOK."
        )

    existing_rows = [] if args.skip_workbook_dedupe else load_existing_rows(workbook_path, args.sheet)
    existing_keys = {vendor_key(row) for row in existing_rows}
    alias_path = Path(args.project_aliases) if args.project_aliases else default_alias_path()
    project_name_aliases = load_project_name_aliases(alias_path)

    source_first_seen_after = str(args.first_seen_after or "").strip()
    lvr_records = load_lvr_records(
        db_path,
        args.city_code,
        args.kind,
        first_seen_after=source_first_seen_after,
    )
    source_first_seen_watermark = max(
        (str(record.get("_first_seen_at") or "") for record in lvr_records),
        default="",
    )
    source_releases = sorted(
        {str(record.get("_source_release") or "") for record in lvr_records if record.get("_source_release")}
    )
    transformed = [transform_record(record, project_name_aliases) for record in lvr_records]
    trade_month_filter = str(args.trade_month or "").strip()
    if trade_month_filter:
        transformed = [row for row in transformed if trade_month(row) == trade_month_filter]
    unresolved_project_names = project_names_requiring_alias(transformed)
    if unresolved_project_names and not args.allow_unknown_project_names:
        write_report(
            existing_rows=existing_rows,
            transformed_rows=transformed,
            new_rows=[],
            trade_month_filter=trade_month_filter,
            source_first_seen_after=source_first_seen_after,
            source_first_seen_watermark=source_first_seen_watermark,
            source_releases=source_releases,
            project_alias_path=alias_path,
            unresolved_project_names=unresolved_project_names,
            merged_output_path=output_path,
            new_output_path=new_output_path,
            output_path=report_output_path,
        )
        names = ", ".join(item["official_name"] for item in unresolved_project_names)
        raise ProjectAliasError(
            f"Unresolved project names contain '?': {names}. "
            f"Add mappings to {alias_path}, then rerun."
        )
    new_rows = [row for row in transformed if vendor_key(row) not in existing_keys]
    merged_rows = existing_rows + new_rows

    write_rows(merged_rows, output_path)
    write_rows(new_rows, new_output_path)
    write_report(
        existing_rows=existing_rows,
        transformed_rows=transformed,
        new_rows=new_rows,
        trade_month_filter=trade_month_filter,
        source_first_seen_after=source_first_seen_after,
        source_first_seen_watermark=source_first_seen_watermark,
        source_releases=source_releases,
        project_alias_path=alias_path,
        unresolved_project_names=[],
        merged_output_path=output_path,
        new_output_path=new_output_path,
        output_path=report_output_path,
    )

    print(f"Existing rows: {len(existing_rows)}")
    print(f"Candidate LVR rows: {len(transformed)}")
    print(f"Rows appended: {len(new_rows)}")
    print(f"Merged CSV: {output_path}")
    print(f"New-row CSV: {new_output_path}")
    print(f"Report JSON: {report_output_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Merge MOI LVR land records into the vendor Data-sheet format.")
    parser.add_argument(
        "--data-dir",
        default=DEFAULT_DATA_DIR,
        help="Folder containing lvr_land.sqlite3, vendor workbook, and processed outputs.",
    )
    parser.add_argument(
        "--workbook",
        default=None,
        help="Legacy local dedupe workbook. Not needed with --skip-workbook-dedupe.",
    )
    parser.add_argument(
        "--skip-workbook-dedupe",
        action="store_true",
        help="Export all transformed candidates so the city-specific cloud sheet can be the dedupe source.",
    )
    parser.add_argument(
        "--db",
        default=None,
        help="LVR SQLite database. Defaults to <data-dir>/lvr_land.sqlite3.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Merged vendor CSV output. Defaults to <data-dir>/processed/vendor_data_merged.csv.",
    )
    parser.add_argument(
        "--new-output",
        default=None,
        help="New-row CSV output. Defaults to <data-dir>/processed/vendor_data_new_rows.csv.",
    )
    parser.add_argument(
        "--report-output",
        default=None,
        help="JSON report output. Defaults to <data-dir>/processed/vendor_update_report.json.",
    )
    parser.add_argument("--sheet", default="Data")
    parser.add_argument(
        "--city-code",
        default="A",
        help="MOI city code for one of the 22 current Taiwan counties or cities.",
    )
    parser.add_argument("--kind", default="b", help="LVR data kind. b = pre-sale.")
    parser.add_argument(
        "--trade-month",
        default="",
        help="Optional ROC trade month filter such as 11505. When set, only this trade month is exported.",
    )
    parser.add_argument(
        "--first-seen-after",
        default="",
        help="Optional SQLite first_seen_at watermark; export only records discovered after this timestamp.",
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
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
