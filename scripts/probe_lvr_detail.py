from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lvr_detail_client import (
    TOWN_CODE_BY_CITY_AND_NAME,
    MOI_BASE_URL,
    MoiQueryPriceClient,
    find_detail_match,
    make_sale_query_payload,
)


DEFAULT_DATA_DIR = "house_price/data"


def run(args: argparse.Namespace) -> int:
    client = MoiQueryPriceClient(timeout=args.timeout)
    client.warm_up()

    town_code = args.town_code or TOWN_CODE_BY_CITY_AND_NAME[args.city_code][args.district]
    payload = make_sale_query_payload(
        city_code=args.city_code,
        town_code=town_code,
        roc_year=args.roc_year,
        start_month=args.month,
        ptype=args.ptype,
    )
    rows = client.query_price(payload)

    source_row = {
        "建案名稱": args.project,
        "棟及號": args.unit,
        "交易日期": args.trade_date,
        "總價(萬元)": args.total_price,
        "總面積\n (坪)": args.total_area,
    }
    match = find_detail_match(source_row, rows)

    output_dir = Path(args.output_dir) if args.output_dir else Path(args.data_dir) / "processed" / "detail_probe"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{args.project}_{args.unit}_{args.trade_date.replace('/', '')}.json"
    payload_path = output_dir / "last_query_payload.json"

    output_path.write_text(
        json.dumps(
            {
                "source": source_row,
                "matched": match.api_row if match else None,
                "ratio": match.ratio if match else None,
                "query_rows": len(rows),
                "source_url": MOI_BASE_URL,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    payload_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Query rows: {len(rows)}")
    if not match:
        print("Matched row: not found")
        print(f"Raw probe output: {output_path}")
        return 2

    print(f"Matched row sq: {match.api_row.get('sq', '')}")
    print(f"Official 主建物佔比: {match.ratio:.4f}")
    print(f"Raw probe output: {output_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Probe MOI QueryPrice and extract official 主建物佔比.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--trade-date", required=True, help="ROC date, for example 0115/03/29 or 115/03/29.")
    parser.add_argument("--total-price", required=True, help="Total price in 10k TWD, matching vendor Data.")
    parser.add_argument("--total-area", required=True, help="Total area in ping, matching vendor Data.")
    parser.add_argument("--district", default="文山區")
    parser.add_argument("--city-code", default="A")
    parser.add_argument("--town-code", default="")
    parser.add_argument("--roc-year", default="115")
    parser.add_argument("--month", default="3")
    parser.add_argument("--ptype", default="2")
    parser.add_argument(
        "--data-dir",
        default=DEFAULT_DATA_DIR,
        help="Folder used to derive the default probe output path.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Probe output folder. Defaults to <data-dir>/processed/detail_probe.",
    )
    parser.add_argument("--timeout", type=int, default=30)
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
