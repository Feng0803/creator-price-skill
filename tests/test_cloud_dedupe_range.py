from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from update_google_sheet import VENDOR_HEADERS, cloud_new_rows


class CloudDedupeTests(unittest.TestCase):
    def test_normalizes_display_formats_without_treating_distinct_buildings_as_duplicates(self) -> None:
        cloud = [
            VENDOR_HEADERS[:7],
            ["台東縣", "台東市", "臺東市 中山路1號", "A棟", "建案", "1150711", "1,000.00"],
        ]
        existing = {
            "縣市": "台東縣",
            "行政區": "台東市",
            "建物坐落": "台東市中山路1號",
            "棟及號": "A棟",
            "建案名稱": "建案",
            "交易日期": "0115/07/11",
            "總價(萬元)": "1000",
        }
        distinct = dict(existing)
        distinct["棟及號"] = "B棟"

        with patch("update_google_sheet.sheet_values", return_value=cloud):
            output, _, stats = cloud_new_rows(
                object(), "spreadsheet-id", "Data", [existing, distinct]
            )

        self.assertEqual(output, [distinct])
        self.assertEqual(stats["already_exists_in_cloud"], 1)
        self.assertEqual(stats["rows_to_insert"], 1)

    def test_reads_only_business_key_columns(self) -> None:
        cloud = [
            VENDOR_HEADERS[:7],
            ["台北市", "中正區", "地址", "A棟", "建案", "0115/01/01", "1000"],
        ]
        existing = {
            "縣市": "台北市",
            "行政區": "中正區",
            "建物坐落": "地址",
            "棟及號": "A棟",
            "建案名稱": "建案",
            "交易日期": "0115/01/01",
            "總價(萬元)": "1000",
        }
        new = dict(existing)
        new["棟及號"] = "B棟"

        service = object()
        with patch("update_google_sheet.sheet_values", return_value=cloud) as reader:
            output, _, stats = cloud_new_rows(service, "spreadsheet-id", "Data", [existing, new])

        reader.assert_called_once_with(service, "spreadsheet-id", "Data!A:G")
        self.assertEqual(output, [new])
        self.assertEqual(stats["already_exists_in_cloud"], 1)
        self.assertEqual(stats["rows_to_insert"], 1)


if __name__ == "__main__":
    unittest.main()
