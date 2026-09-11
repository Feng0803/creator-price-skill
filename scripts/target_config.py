from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from city_config import DATA_SHEET, normalize_city_name


SPREADSHEET_ID_PATTERN = re.compile(r"/spreadsheets/d/([^/]+)")


@dataclass(frozen=True)
class CityTarget:
    city: str
    spreadsheet_id: str
    sheet: str = DATA_SHEET


def normalize_spreadsheet_id(value: Any) -> str:
    text = str(value or "").strip()
    match = SPREADSHEET_ID_PATTERN.search(text)
    return match.group(1) if match else text


def load_city_targets(path: str | Path) -> dict[str, CityTarget]:
    target_path = Path(path)
    payload = json.loads(target_path.read_text(encoding="utf-8"))
    raw_targets = payload.get("targets") if isinstance(payload, dict) else None
    if not isinstance(raw_targets, dict):
        raise ValueError(f"Target config must contain a 'targets' object: {target_path}")

    targets: dict[str, CityTarget] = {}
    spreadsheet_owners: dict[str, str] = {}
    for raw_city, raw_target in raw_targets.items():
        city = normalize_city_name(str(raw_city))
        if city in targets:
            raise ValueError(f"Duplicate target city after normalization: {city}")

        if isinstance(raw_target, str):
            spreadsheet_id = normalize_spreadsheet_id(raw_target)
            sheet = DATA_SHEET
        elif isinstance(raw_target, dict):
            spreadsheet_id = normalize_spreadsheet_id(
                raw_target.get("spreadsheet_id") or raw_target.get("spreadsheet_url")
            )
            sheet = str(raw_target.get("sheet") or DATA_SHEET).strip()
        else:
            raise ValueError(f"Target for {city} must be a spreadsheet ID, URL, or object.")

        if not spreadsheet_id:
            raise ValueError(f"Missing spreadsheet_id for {city}.")
        if sheet != DATA_SHEET:
            raise ValueError(f"Target sheet for {city} must be '{DATA_SHEET}', got '{sheet}'.")
        if spreadsheet_id in spreadsheet_owners:
            other_city = spreadsheet_owners[spreadsheet_id]
            raise ValueError(
                f"Each city must use a separate spreadsheet: {city} and {other_city} share {spreadsheet_id}."
            )

        spreadsheet_owners[spreadsheet_id] = city
        targets[city] = CityTarget(city=city, spreadsheet_id=spreadsheet_id, sheet=sheet)
    return targets


def selected_city_targets(
    targets: dict[str, CityTarget], selected_cities: list[str]
) -> dict[str, CityTarget]:
    missing = [city for city in selected_cities if city not in targets]
    if missing:
        raise ValueError(f"Missing spreadsheet targets for: {', '.join(missing)}")
    return {city: targets[city] for city in selected_cities}
