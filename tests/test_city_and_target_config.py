from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from city_config import ALL_CITY_NAMES, city_config, normalize_city_name, resolve_city_names
from export_vendor_data import default_alias_path, load_project_name_aliases
from fetch_lvr_land import CITY_CODES as DOWNLOAD_CITY_CODES
from run_batch_update import BUNDLED_TARGETS_FILE, resolve_city_selection, resolve_targets
from target_config import load_city_targets, selected_city_targets


class CityConfigTests(unittest.TestCase):
    def test_all_current_cities_have_unique_codes_and_data_sheet(self) -> None:
        self.assertEqual(len(ALL_CITY_NAMES), 22)
        self.assertEqual(len({city_config(name).city_code for name in ALL_CITY_NAMES}), 22)
        self.assertEqual({city_config(name).sheet for name in ALL_CITY_NAMES}, {"Data"})

    def test_common_tai_variants_are_normalized(self) -> None:
        self.assertEqual(normalize_city_name("臺北市"), "台北市")
        self.assertEqual(normalize_city_name("臺中市"), "台中市")
        self.assertEqual(normalize_city_name("臺東縣"), "台東縣")
        self.assertEqual(resolve_city_names(["全台"]), ALL_CITY_NAMES)

    def test_downloader_city_codes_cover_every_current_city(self) -> None:
        for name in ALL_CITY_NAMES:
            code = city_config(name).city_code.lower()
            self.assertIn(code, DOWNLOAD_CITY_CODES)
            self.assertEqual(normalize_city_name(DOWNLOAD_CITY_CODES[code]), name)


class TargetConfigTests(unittest.TestCase):
    def write_config(self, payload: dict) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "targets.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def test_loads_ids_and_urls(self) -> None:
        path = self.write_config(
            {
                "targets": {
                    "台北市": {"spreadsheet_id": "taipei-id", "sheet": "Data"},
                    "臺中市": "https://docs.google.com/spreadsheets/d/taichung-id/edit",
                }
            }
        )
        targets = load_city_targets(path)
        self.assertEqual(targets["台北市"].spreadsheet_id, "taipei-id")
        self.assertEqual(targets["台中市"].spreadsheet_id, "taichung-id")

    def test_bundled_config_has_21_independent_targets(self) -> None:
        targets = load_city_targets(BUNDLED_TARGETS_FILE)
        self.assertEqual(len(targets), 21)
        self.assertEqual(set(targets), set(ALL_CITY_NAMES) - {"連江縣"})

    def test_bundled_project_aliases_load_without_configuration(self) -> None:
        bundled_aliases = json.loads(default_alias_path().read_text(encoding="utf-8"))
        loaded_aliases = load_project_name_aliases()
        self.assertTrue(bundled_aliases)
        for source_name, resolved_name in bundled_aliases.items():
            self.assertEqual(loaded_aliases[source_name], resolved_name)

    def test_configured_selector_defaults_to_bundled_targets(self) -> None:
        args = argparse.Namespace(cities=["configured"], targets_file="", spreadsheet_id="")
        cities, targets = resolve_city_selection(args)
        self.assertEqual(cities, list(load_city_targets(BUNDLED_TARGETS_FILE)))
        self.assertEqual(list(targets), cities)
        self.assertEqual(args.targets_file, str(BUNDLED_TARGETS_FILE))

    def test_named_city_defaults_to_bundled_target(self) -> None:
        args = argparse.Namespace(cities=["台北市"], targets_file="", spreadsheet_id="")
        cities, targets = resolve_city_selection(args)
        self.assertEqual(cities, ["台北市"])
        self.assertEqual(targets["台北市"], load_city_targets(BUNDLED_TARGETS_FILE)["台北市"])

    def test_rejects_shared_spreadsheet(self) -> None:
        path = self.write_config(
            {"targets": {"台北市": "same-id", "新北市": "same-id"}}
        )
        with self.assertRaisesRegex(ValueError, "separate spreadsheet"):
            load_city_targets(path)

    def test_rejects_missing_selected_city(self) -> None:
        path = self.write_config({"targets": {"台北市": "taipei-id"}})
        with self.assertRaisesRegex(ValueError, "新北市"):
            selected_city_targets(load_city_targets(path), ["台北市", "新北市"])

    def test_single_spreadsheet_legacy_mode_rejects_multiple_cities(self) -> None:
        args = argparse.Namespace(targets_file="", spreadsheet_id="one-id")
        with self.assertRaisesRegex(ValueError, "exactly one city"):
            resolve_targets(args, ["台北市", "新北市"])

    def test_configured_selector_uses_only_targets_in_file_order(self) -> None:
        path = self.write_config(
            {"targets": {"台北市": "taipei-id", "澎湖縣": "penghu-id"}}
        )
        args = argparse.Namespace(
            cities=["configured"], targets_file=str(path), spreadsheet_id=""
        )
        cities, targets = resolve_city_selection(args)
        self.assertEqual(cities, ["台北市", "澎湖縣"])
        self.assertEqual(list(targets), cities)

    def test_configured_selector_rejects_mixed_city_names(self) -> None:
        path = self.write_config({"targets": {"台北市": "taipei-id"}})
        args = argparse.Namespace(
            cities=["configured", "新北市"], targets_file=str(path), spreadsheet_id=""
        )
        with self.assertRaisesRegex(ValueError, "cannot be combined"):
            resolve_city_selection(args)


if __name__ == "__main__":
    unittest.main()
