from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import update_google_sheet


class PreDedupedUpdateTests(unittest.TestCase):
    def test_dry_run_skips_second_cloud_read(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "new.csv"
            payload_path = root / "payload.json"
            report_path = root / "report.json"
            row = {header: "" for header in update_google_sheet.VENDOR_HEADERS}
            row.update(
                {
                    "縣市": "台北市",
                    "行政區": "中正區",
                    "建物坐落": "測試路1號",
                    "棟及號": "A棟",
                    "建案名稱": "測試案",
                    "交易日期": "0115/01/01",
                    "總價(萬元)": "1000",
                }
            )
            with input_path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=update_google_sheet.VENDOR_HEADERS)
                writer.writeheader()
                writer.writerow(row)

            argv = [
                "update_google_sheet.py",
                "--input",
                str(input_path),
                "--spreadsheet-id",
                "test-id",
                "--target-sheet",
                "Data",
                "--city-name",
                "台北市",
                "--pre-deduped",
                "--payload-output",
                str(payload_path),
                "--summary-output",
                str(report_path),
            ]
            with patch.object(sys, "argv", argv), patch.object(
                update_google_sheet,
                "build_sheets_service",
                side_effect=AssertionError("pre-deduped dry-run must not access Google Sheets"),
            ), redirect_stdout(io.StringIO()):
                self.assertEqual(update_google_sheet.main(), 0)

            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(report["pre_deduped_input"])
            self.assertFalse(report["cloud_dedupe_performed"])
            self.assertEqual(report["rows_to_insert"], 1)


if __name__ == "__main__":
    unittest.main()
