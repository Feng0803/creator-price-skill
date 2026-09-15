from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path


sys.modules.setdefault("openpyxl", types.ModuleType("openpyxl"))

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from export_vendor_data import load_lvr_records
from run_batch_update import (
    PROCESSOR_VERSION,
    STATE_VERSION,
    build_batch_summary,
    compact_city_summary,
    city_incremental_watermark,
    load_update_state,
    record_successful_apply,
    should_stop_after_city,
)


class IncrementalExportTests(unittest.TestCase):
    def test_filters_in_sqlite_by_first_seen_watermark(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "lvr.sqlite3"
            connection = sqlite3.connect(db_path)
            connection.execute(
                """
                CREATE TABLE transactions (
                    row_hash TEXT PRIMARY KEY,
                    first_seen_at TEXT NOT NULL,
                    source_release TEXT NOT NULL,
                    data_type TEXT NOT NULL,
                    city_code TEXT NOT NULL,
                    raw_json TEXT NOT NULL
                )
                """
            )
            for suffix, first_seen in (("old", "2026-01-01T00:00:00+00:00"), ("new", "2026-02-01T00:00:00+00:00")):
                connection.execute(
                    "INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        suffix,
                        first_seen,
                        f"release-{suffix}",
                        "預售屋",
                        "A",
                        json.dumps({"建案名稱": suffix}, ensure_ascii=False),
                    ),
                )
            connection.commit()
            connection.close()

            records = load_lvr_records(
                db_path,
                "A",
                "b",
                first_seen_after="2026-01-15T00:00:00+00:00",
            )

        self.assertEqual([record["建案名稱"] for record in records], ["new"])
        self.assertEqual(records[0]["_source_release"], "release-new")

    def test_state_advances_only_from_success_summary(self) -> None:
        state = {"version": STATE_VERSION, "processor_version": PROCESSOR_VERSION, "cities": {}}
        changed = record_successful_apply(
            state,
            {
                "city": "台北市",
                "spreadsheet_id": "sheet-id",
                "finished_at": "2026-02-02T00:00:00+00:00",
                "source_first_seen_watermark": "2026-02-01T00:00:00+00:00",
                "source_releases": ["release-new"],
            },
        )
        self.assertTrue(changed)
        self.assertEqual(
            city_incremental_watermark(state, "台北市", "sheet-id"),
            "2026-02-01T00:00:00+00:00",
        )
        self.assertEqual(city_incremental_watermark(state, "台北市", "replacement-sheet"), "")

    def test_processor_version_change_forces_fresh_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "version": STATE_VERSION,
                        "processor_version": PROCESSOR_VERSION - 1,
                        "cities": {"台北市": {"sqlite_first_seen_watermark": "old"}},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            state = load_update_state(state_path)
        self.assertEqual(state["cities"], {})
        self.assertEqual(state["reset_from_processor_version"], PROCESSOR_VERSION - 1)

    def test_compact_summary_keeps_dedupe_breakdown(self) -> None:
        compact = compact_city_summary(
            {
                "city": "台中市",
                "already_exists_in_cloud": 261,
                "exact_cloud_matches": 250,
                "relaxed_cloud_matches": 11,
                "rows_to_insert": 1,
            }
        )

        self.assertEqual(compact["already_exists_in_cloud"], 261)
        self.assertEqual(compact["exact_cloud_matches"], 250)
        self.assertEqual(compact["relaxed_cloud_matches"], 11)
        self.assertEqual(compact["rows_to_insert"], 1)

    def test_apply_stops_after_a_city_failure_but_dry_run_can_continue(self) -> None:
        self.assertTrue(should_stop_after_city("apply", {"status": "failed"}))
        self.assertFalse(should_stop_after_city("apply", {"status": "ok"}))
        self.assertFalse(should_stop_after_city("dry-run", {"status": "failed"}))

    def test_batch_summary_totals_keep_dedupe_breakdown(self) -> None:
        args = argparse.Namespace(
            mode="dry-run",
            targets_file="targets.json",
            state_file="state.json",
            full_history=True,
            city_delay_seconds=0.0,
            cities=["configured"],
        )
        summary = build_batch_summary(
            args,
            [
                {"city": "台中市", "status": "ok", "exact_cloud_matches": 250, "relaxed_cloud_matches": 11, "rows_to_insert": 1},
                {"city": "桃園市", "status": "ok", "exact_cloud_matches": 644, "relaxed_cloud_matches": 54, "rows_to_insert": 4},
            ],
            Path("summary.json"),
        )

        self.assertEqual(summary["exact_cloud_matches_total"], 894)
        self.assertEqual(summary["relaxed_cloud_matches_total"], 65)
        self.assertEqual(summary["rows_to_insert_total"], 5)


if __name__ == "__main__":
    unittest.main()
