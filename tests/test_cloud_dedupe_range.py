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

    def test_matches_same_dfg_when_address_or_project_agrees(self) -> None:
        cloud = [
            VENDOR_HEADERS[:7],
            ["台中市", "西屯區", "地址甲", "A棟5樓", "建案甲", "0115/07/11", "1000"],
        ]
        same_address = {
            "縣市": "台中市",
            "行政區": "西屯區",
            "建物坐落": "地址甲",
            "棟及號": "A棟5樓",
            "建案名稱": "修正後建案名",
            "交易日期": "1150711",
            "總價(萬元)": "1,000.00",
        }
        same_project = dict(same_address)
        same_project["建物坐落"] = "修正後地址"
        same_project["建案名稱"] = "建案甲"

        with patch("update_google_sheet.sheet_values", return_value=cloud):
            output, _, stats = cloud_new_rows(
                object(), "spreadsheet-id", "Data", [same_address, same_project]
            )

        self.assertEqual(output, [])
        self.assertEqual(stats["already_exists_in_cloud"], 2)
        self.assertEqual(stats["exact_cloud_matches"], 0)
        self.assertEqual(stats["relaxed_cloud_matches"], 2)

    def test_does_not_match_same_dfg_when_address_and_project_both_differ(self) -> None:
        cloud = [
            VENDOR_HEADERS[:7],
            ["台中市", "西屯區", "地址甲", "A棟5樓", "建案甲", "0115/07/11", "1000"],
        ]
        distinct = {
            "縣市": "台中市",
            "行政區": "北屯區",
            "建物坐落": "地址乙",
            "棟及號": "A棟5樓",
            "建案名稱": "建案乙",
            "交易日期": "1150711",
            "總價(萬元)": "1000",
        }

        with patch("update_google_sheet.sheet_values", return_value=cloud):
            output, _, stats = cloud_new_rows(object(), "spreadsheet-id", "Data", [distinct])

        self.assertEqual(output, [distinct])
        self.assertEqual(stats["already_exists_in_cloud"], 0)

    def test_blank_building_still_matches_when_address_agrees(self) -> None:
        cloud = [
            VENDOR_HEADERS[:7],
            ["新北市", "板橋區", "地址甲", "", "建案甲", "0115/07/11", "1000"],
        ]
        changed_project = {
            "縣市": "新北市",
            "行政區": "板橋區",
            "建物坐落": "地址甲",
            "棟及號": "",
            "建案名稱": "建案乙",
            "交易日期": "0115/07/11",
            "總價(萬元)": "1000",
        }

        with patch("update_google_sheet.sheet_values", return_value=cloud):
            output, _, stats = cloud_new_rows(
                object(), "spreadsheet-id", "Data", [changed_project]
            )

        self.assertEqual(output, [])
        self.assertEqual(stats["already_exists_in_cloud"], 1)
        self.assertEqual(stats["relaxed_cloud_matches"], 1)

    def test_applies_relaxed_rule_to_duplicate_input_rows(self) -> None:
        cloud = [VENDOR_HEADERS[:7]]
        first = {
            "縣市": "桃園市",
            "行政區": "桃園區",
            "建物坐落": "地址甲",
            "棟及號": "A棟5樓",
            "建案名稱": "建案甲",
            "交易日期": "0115/07/11",
            "總價(萬元)": "1000",
        }
        renamed = dict(first)
        renamed["建案名稱"] = "建案甲二期"

        with patch("update_google_sheet.sheet_values", return_value=cloud):
            output, _, stats = cloud_new_rows(
                object(), "spreadsheet-id", "Data", [first, renamed]
            )

        self.assertEqual(output, [first])
        self.assertEqual(stats["duplicate_input_rows"], 1)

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
