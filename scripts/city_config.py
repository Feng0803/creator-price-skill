from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CityConfig:
    name: str
    city_code: str
    sheet: str


TAIPEI = "\u53f0\u5317\u5e02"
NEW_TAIPEI = "\u65b0\u5317\u5e02"
TAOYUAN = "\u6843\u5712\u5e02"
HSINCHU_CITY = "\u65b0\u7af9\u5e02"
HSINCHU_COUNTY = "\u65b0\u7af9\u7e23"
TAICHUNG = "\u53f0\u4e2d\u5e02"
TAINAN = "\u53f0\u5357\u5e02"
KAOHSIUNG = "\u9ad8\u96c4\u5e02"

CITY_CONFIGS: dict[str, CityConfig] = {
    TAIPEI: CityConfig(TAIPEI, "A", "Data"),
    NEW_TAIPEI: CityConfig(NEW_TAIPEI, "F", NEW_TAIPEI),
    TAOYUAN: CityConfig(TAOYUAN, "H", TAOYUAN),
    HSINCHU_CITY: CityConfig(HSINCHU_CITY, "O", HSINCHU_CITY),
    HSINCHU_COUNTY: CityConfig(HSINCHU_COUNTY, "J", HSINCHU_COUNTY),
    TAICHUNG: CityConfig(TAICHUNG, "B", TAICHUNG),
    TAINAN: CityConfig(TAINAN, "D", TAINAN),
    KAOHSIUNG: CityConfig(KAOHSIUNG, "E", KAOHSIUNG),
}

CITY_ALIASES: dict[str, str] = {
    "\u81fa\u5317\u5e02": TAIPEI,
    "\u53f0\u5317": TAIPEI,
    "\u81fa\u5317": TAIPEI,
    "\u65b0\u5317": NEW_TAIPEI,
    "\u6843\u5712": TAOYUAN,
    "\u65b0\u7af9": HSINCHU_CITY,
    "\u7af9\u5e02": HSINCHU_CITY,
    "\u7af9\u7e23": HSINCHU_COUNTY,
    "\u53f0\u4e2d": TAICHUNG,
    "\u81fa\u4e2d": TAICHUNG,
    "\u81fa\u4e2d\u5e02": TAICHUNG,
    "\u53f0\u5357": TAINAN,
    "\u81fa\u5357": TAINAN,
    "\u81fa\u5357\u5e02": TAINAN,
    "\u9ad8\u96c4": KAOHSIUNG,
}

ALL_CITY_NAMES = list(CITY_CONFIGS)
NON_TAIPEI_CITY_NAMES = [name for name in ALL_CITY_NAMES if name != TAIPEI]

ALL_TOKENS = {"all", "*", "\u5168\u90e8", "\u5168\u90e8\u7e23\u5e02"}
NON_TAIPEI_TOKENS = {
    "non-taipei",
    "other",
    "\u975e\u53f0\u5317",
    "\u975e\u81fa\u5317",
    "\u5176\u4ed6\u7e23\u5e02",
}


def split_city_tokens(values: list[str]) -> list[str]:
    tokens: list[str] = []
    for value in values:
        for part in str(value).replace(",", " ").replace("\u3001", " ").replace("\uff0c", " ").split():
            if part.strip():
                tokens.append(part.strip())
    return tokens


def normalize_city_name(value: str) -> str:
    token = value.strip()
    if token in CITY_CONFIGS:
        return token
    if token in CITY_ALIASES:
        return CITY_ALIASES[token]
    raise ValueError(f"Unsupported city: {value}")


def resolve_city_names(values: list[str]) -> list[str]:
    tokens = split_city_tokens(values)
    if not tokens:
        raise ValueError("At least one city is required. Use --cities <city...|all>.")

    lowered = {token.lower() for token in tokens}
    if lowered & ALL_TOKENS or any(token in ALL_TOKENS for token in tokens):
        return ALL_CITY_NAMES
    if lowered & NON_TAIPEI_TOKENS or any(token in NON_TAIPEI_TOKENS for token in tokens):
        return NON_TAIPEI_CITY_NAMES

    resolved: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        name = normalize_city_name(token)
        if name not in seen:
            resolved.append(name)
            seen.add(name)
    return resolved


def city_config(name: str) -> CityConfig:
    return CITY_CONFIGS[normalize_city_name(name)]
