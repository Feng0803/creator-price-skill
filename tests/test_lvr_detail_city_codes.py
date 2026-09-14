from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from city_config import ALL_CITY_NAMES
from lvr_detail_client import CITY_CODE_BY_CITY_NAME, MoiQueryPriceClient


class DetailCityCodeTests(unittest.TestCase):
    def test_query_price_knows_all_current_cities(self) -> None:
        self.assertEqual(
            {CITY_CODE_BY_CITY_NAME[name] for name in ALL_CITY_NAMES},
            {"A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "M", "N", "O", "P", "Q", "T", "U", "V", "W", "X", "Z"},
        )

    def test_town_codes_are_loaded_from_official_endpoint(self) -> None:
        response = Mock()
        response.json.return_value = [
            {"title": "仁愛區", "code": "C01"},
            {"title": "信義區", "code": "C02"},
        ]
        client = MoiQueryPriceClient(timeout=5)
        client.session = Mock()
        client.session.get.return_value = response

        result = client.town_codes("C")

        self.assertEqual(result, {"仁愛區": "C01", "信義區": "C02"})
        client.session.get.assert_called_once_with(
            "https://lvr.land.moi.gov.tw/SERVICE/CITY/C/",
            timeout=5,
        )
        response.raise_for_status.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
