from __future__ import annotations

from dataclasses import dataclass


DATA_SHEET = "Data"


@dataclass(frozen=True)
class CityConfig:
    name: str
    city_code: str
    sheet: str = DATA_SHEET


CITY_CONFIGS: dict[str, CityConfig] = {
    "台北市": CityConfig("台北市", "A"),
    "台中市": CityConfig("台中市", "B"),
    "基隆市": CityConfig("基隆市", "C"),
    "台南市": CityConfig("台南市", "D"),
    "高雄市": CityConfig("高雄市", "E"),
    "新北市": CityConfig("新北市", "F"),
    "宜蘭縣": CityConfig("宜蘭縣", "G"),
    "桃園市": CityConfig("桃園市", "H"),
    "嘉義市": CityConfig("嘉義市", "I"),
    "新竹縣": CityConfig("新竹縣", "J"),
    "苗栗縣": CityConfig("苗栗縣", "K"),
    "南投縣": CityConfig("南投縣", "M"),
    "彰化縣": CityConfig("彰化縣", "N"),
    "新竹市": CityConfig("新竹市", "O"),
    "雲林縣": CityConfig("雲林縣", "P"),
    "嘉義縣": CityConfig("嘉義縣", "Q"),
    "屏東縣": CityConfig("屏東縣", "T"),
    "花蓮縣": CityConfig("花蓮縣", "U"),
    "台東縣": CityConfig("台東縣", "V"),
    "金門縣": CityConfig("金門縣", "W"),
    "澎湖縣": CityConfig("澎湖縣", "X"),
    "連江縣": CityConfig("連江縣", "Z"),
}

TAIPEI = "台北市"
ALL_CITY_NAMES = list(CITY_CONFIGS)
NON_TAIPEI_CITY_NAMES = [name for name in ALL_CITY_NAMES if name != TAIPEI]

CITY_ALIASES: dict[str, str] = {
    "臺北市": "台北市",
    "台北": "台北市",
    "臺北": "台北市",
    "新北": "新北市",
    "桃園": "桃園市",
    "新竹": "新竹市",
    "竹市": "新竹市",
    "竹縣": "新竹縣",
    "台中": "台中市",
    "臺中": "台中市",
    "臺中市": "台中市",
    "台南": "台南市",
    "臺南": "台南市",
    "臺南市": "台南市",
    "高雄": "高雄市",
    "基隆": "基隆市",
    "宜蘭": "宜蘭縣",
    "苗栗": "苗栗縣",
    "南投": "南投縣",
    "彰化": "彰化縣",
    "雲林": "雲林縣",
    "屏東": "屏東縣",
    "花蓮": "花蓮縣",
    "台東": "台東縣",
    "臺東": "台東縣",
    "臺東縣": "台東縣",
    "金門": "金門縣",
    "澎湖": "澎湖縣",
    "連江": "連江縣",
}

ALL_TOKENS = {"all", "*", "全部", "全部縣市", "全台"}
NON_TAIPEI_TOKENS = {"non-taipei", "other", "非台北", "非臺北", "其他縣市"}


def split_city_tokens(values: list[str]) -> list[str]:
    tokens: list[str] = []
    for value in values:
        for part in str(value).replace(",", " ").replace("、", " ").replace("，", " ").split():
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
