from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import sqlite3
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path


CURRENT_URL = "https://plvr.land.moi.gov.tw/Download?type=zip&fileName=lvr_landcsv.zip"
SEASON_URL = "https://plvr.land.moi.gov.tw/DownloadSeason?season={season}&type=zip&fileName=lvr_landcsv.zip"

CITY_CODES = {
    "a": "臺北市",
    "b": "臺中市",
    "c": "基隆市",
    "d": "臺南市",
    "e": "高雄市",
    "f": "新北市",
    "g": "宜蘭縣",
    "h": "桃園市",
    "i": "嘉義市",
    "j": "新竹縣",
    "k": "苗栗縣",
    "l": "臺中縣",
    "m": "南投縣",
    "n": "彰化縣",
    "o": "新竹市",
    "p": "雲林縣",
    "q": "嘉義縣",
    "r": "臺南縣",
    "s": "高雄縣",
    "t": "屏東縣",
    "u": "花蓮縣",
    "v": "臺東縣",
    "w": "金門縣",
    "x": "澎湖縣",
    "y": "陽明山",
    "z": "連江縣",
}

DATA_TYPES = {
    "a": "買賣",
    "b": "預售屋",
    "c": "租賃",
}


def now_stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d_%H%M%S")


def download(url: str, target: Path) -> None:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 lvr-land-fetcher/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"download failed: {exc}") from exc

    if not data.startswith(b"PK"):
        sample = data[:200].decode("utf-8", errors="ignore")
        raise RuntimeError(f"download did not return a zip file: {sample!r}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def safe_extract(zip_path: Path, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    root = target_dir.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            destination = (target_dir / member.filename).resolve()
            if root not in destination.parents and destination != root:
                raise RuntimeError(f"unsafe zip path: {member.filename}")
        archive.extractall(target_dir)


def file_parts(csv_path: Path) -> tuple[str, str] | None:
    parts = csv_path.stem.lower().split("_")
    if len(parts) == 4 and parts[1] == "lvr" and parts[2] == "land":
        return parts[0], parts[3]
    return None


def normalized_record_hash(record: dict[str, str]) -> str:
    stable = {
        key: value
        for key, value in record.items()
        if not key.startswith("_來源") and key != "_抓取批次"
    }
    payload = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def iter_records(extract_dir: Path, kinds: set[str]):
    for csv_path in sorted(extract_dir.rglob("*_lvr_land_*.csv")):
        parts = file_parts(csv_path)
        if parts is None:
            continue

        city_code, data_type_code = parts
        if data_type_code not in kinds:
            continue

        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            try:
                headers = [header.strip() for header in next(reader)]
            except StopIteration:
                continue

            for row_index, row in enumerate(reader, start=2):
                if not row or all(not cell.strip() for cell in row):
                    continue
                # The second row in MOI CSV files is usually an English/schema hint row.
                if row_index == 2 and row[0].strip().lower() in {
                    "the villages and towns urban district",
                    "district",
                }:
                    continue

                values = [cell.strip() for cell in row]
                record = dict(zip(headers, values))
                record["_縣市代碼"] = city_code.upper()
                record["_縣市"] = CITY_CODES.get(city_code, city_code.upper())
                record["_資料類型代碼"] = data_type_code
                record["_資料類型"] = DATA_TYPES.get(data_type_code, data_type_code)
                record["_來源檔案"] = csv_path.name
                yield record


def connect_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            row_hash TEXT PRIMARY KEY,
            first_seen_at TEXT NOT NULL,
            source_release TEXT NOT NULL,
            data_type TEXT NOT NULL,
            city_code TEXT NOT NULL,
            city_name TEXT NOT NULL,
            town TEXT,
            trade_date TEXT,
            community TEXT,
            total_price TEXT,
            unit_price TEXT,
            raw_json TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_transactions_city_type_first_seen
        ON transactions (city_code, data_type, first_seen_at)
        """
    )
    connection.commit()
    return connection


def insert_records(
    connection: sqlite3.Connection,
    records,
    source_release: str,
    seen_at: str,
) -> list[dict[str, str]]:
    new_records: list[dict[str, str]] = []
    for record in records:
        row_hash = normalized_record_hash(record)
        record["_抓取批次"] = source_release
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO transactions (
                row_hash, first_seen_at, source_release, data_type, city_code,
                city_name, town, trade_date, community, total_price, unit_price, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row_hash,
                seen_at,
                source_release,
                record.get("_資料類型", ""),
                record.get("_縣市代碼", ""),
                record.get("_縣市", ""),
                record.get("鄉鎮市區", ""),
                record.get("交易年月日", ""),
                record.get("建案名稱", ""),
                record.get("總價元", ""),
                record.get("單價元平方公尺", ""),
                json.dumps(record, ensure_ascii=False, sort_keys=True),
            ),
        )
        if cursor.rowcount:
            record["_row_hash"] = row_hash
            new_records.append(record)

    connection.commit()
    return new_records


def write_csv(records: list[dict[str, str]], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    preferred = [
        "_row_hash",
        "_抓取批次",
        "_資料類型",
        "_縣市",
        "鄉鎮市區",
        "交易年月日",
        "建案名稱",
        "土地位置建物門牌",
        "總價元",
        "單價元平方公尺",
        "車位總價元",
        "_來源檔案",
    ]
    keys = set()
    for record in records:
        keys.update(record.keys())
    fieldnames = [key for key in preferred if key in keys]
    fieldnames.extend(sorted(keys - set(fieldnames)))

    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)


def run(args: argparse.Namespace) -> int:
    output_dir = Path(args.data_dir)
    raw_dir = output_dir / "raw"
    processed_dir = output_dir / "processed"
    db_path = output_dir / "lvr_land.sqlite3"
    stamp = now_stamp()

    if args.command == "current":
        source_release = f"current_{stamp}"
        url = CURRENT_URL
    else:
        source_release = args.season.upper()
        url = SEASON_URL.format(season=source_release)

    zip_path = raw_dir / f"{source_release}.zip"
    extract_dir = raw_dir / source_release
    print(f"Downloading {url}")
    download(url, zip_path)
    print(f"Extracting {zip_path}")
    safe_extract(zip_path, extract_dir)

    kinds = set(args.kinds.split(","))
    seen_at = dt.datetime.now(dt.timezone.utc).isoformat()
    connection = connect_db(db_path)
    new_records = insert_records(
        connection=connection,
        records=iter_records(extract_dir, kinds),
        source_release=source_release,
        seen_at=seen_at,
    )

    latest_new_path = processed_dir / f"{source_release}_new.csv"
    if new_records:
        write_csv(new_records, latest_new_path)

    total = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    print(f"New records: {len(new_records)}")
    print(f"Database total: {total}")
    print(f"SQLite: {db_path}")
    if new_records:
        print(f"New-record CSV: {latest_new_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Download and deduplicate MOI LVR land CSV data.")
    parser.add_argument(
        "--data-dir",
        "--output-dir",
        dest="data_dir",
        default="house_price/data",
        help="Folder for raw zips, extracted files, processed CSVs, and SQLite.",
    )
    parser.add_argument(
        "--kinds",
        default="a,b",
        help="Comma-separated data types: a=買賣, b=預售屋, c=租賃. Default: a,b",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("current", help="Download the latest Open Data batch.")
    season = subparsers.add_parser("season", help="Download a historical season, e.g. 114S1.")
    season.add_argument("season", help="ROC year and season, e.g. 114S1.")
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
