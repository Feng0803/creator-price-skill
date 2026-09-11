from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from city_config import CITY_ALIASES, CITY_CONFIGS


MOI_HOST = "lvr.land.moi.gov.tw"
MOI_BASE_URL = f"https://{MOI_HOST}"
SQM_PER_PING = 3.305785

CITY_CODE_BY_CITY_NAME = {name: config.city_code for name, config in CITY_CONFIGS.items()}
CITY_CODE_BY_CITY_NAME.update(
    {
        alias: CITY_CONFIGS[canonical].city_code
        for alias, canonical in CITY_ALIASES.items()
        if canonical in CITY_CONFIGS
    }
)

TOWN_CODE_BY_CITY_AND_NAME = {
    "A": {
        "松山區": "A01",
        "大安區": "A02",
        "中正區": "A03",
        "萬華區": "A05",
        "大同區": "A09",
        "中山區": "A10",
        "文山區": "A11",
        "南港區": "A13",
        "內湖區": "A14",
        "士林區": "A15",
        "北投區": "A16",
        "信義區": "A17",
    },
    "F": {
        "新莊區": "F01",
        "林口區": "F02",
        "五股區": "F03",
        "蘆洲區": "F04",
        "三重區": "F05",
        "泰山區": "F06",
        "新店區": "F07",
        "石碇區": "F08",
        "深坑區": "F09",
        "坪林區": "F10",
        "烏來區": "F11",
        "板橋區": "F14",
        "三峽區": "F15",
        "鶯歌區": "F16",
        "樹林區": "F17",
        "中和區": "F18",
        "土城區": "F19",
        "瑞芳區": "F21",
        "平溪區": "F22",
        "雙溪區": "F23",
        "貢寮區": "F24",
        "金山區": "F25",
        "萬里區": "F26",
        "淡水區": "F27",
        "汐止區": "F28",
        "三芝區": "F30",
        "石門區": "F31",
        "八里區": "F32",
        "永和區": "F33",
    },
    "H": {
        "桃園區": "H01",
        "大溪區": "H02",
        "中壢區": "H03",
        "楊梅區": "H04",
        "蘆竹區": "H05",
        "大園區": "H06",
        "龜山區": "H07",
        "八德區": "H08",
        "龍潭區": "H09",
        "平鎮區": "H10",
        "新屋區": "H11",
        "觀音區": "H12",
        "復興區": "H13",
    },
    "O": {
        "新竹市": "O01",
    },
    "J": {
        "竹東鎮": "J02",
        "關西鎮": "J03",
        "新埔鎮": "J04",
        "竹北市": "J05",
        "湖口鄉": "J06",
        "橫山鄉": "J08",
        "新豐鄉": "J09",
        "芎林鄉": "J10",
        "寶山鄉": "J11",
        "北埔鄉": "J12",
        "峨眉鄉": "J13",
        "尖石鄉": "J14",
        "五峰鄉": "J15",
    },
    "B": {
        "中區": "B01",
        "東區": "B02",
        "南區": "B03",
        "西區": "B04",
        "北區": "B05",
        "西屯區": "B06",
        "南屯區": "B07",
        "北屯區": "B08",
        "豐原區": "B09",
        "東勢區": "B10",
        "大甲區": "B11",
        "清水區": "B12",
        "沙鹿區": "B13",
        "梧棲區": "B14",
        "后里區": "B15",
        "神岡區": "B16",
        "潭子區": "B17",
        "大雅區": "B18",
        "新社區": "B19",
        "石岡區": "B20",
        "外埔區": "B21",
        "大安區": "B22",
        "烏日區": "B23",
        "大肚區": "B24",
        "龍井區": "B25",
        "霧峰區": "B26",
        "太平區": "B27",
        "大里區": "B28",
        "和平區": "B29",
    },
    "D": {
        "東區": "D01",
        "南區": "D02",
        "北區": "D04",
        "安南區": "D06",
        "安平區": "D07",
        "中西區": "D08",
        "新營區": "D09",
        "鹽水區": "D10",
        "柳營區": "D11",
        "白河區": "D12",
        "後壁區": "D13",
        "東山區": "D14",
        "麻豆區": "D15",
        "下營區": "D16",
        "六甲區": "D17",
        "官田區": "D18",
        "大內區": "D19",
        "佳里區": "D20",
        "西港區": "D21",
        "七股區": "D22",
        "將軍區": "D23",
        "北門區": "D24",
        "學甲區": "D25",
        "新化區": "D26",
        "善化區": "D27",
        "新市區": "D28",
        "安定區": "D29",
        "山上區": "D30",
        "左鎮區": "D31",
        "仁德區": "D32",
        "歸仁區": "D33",
        "關廟區": "D34",
        "龍崎區": "D35",
        "玉井區": "D36",
        "楠西區": "D37",
        "南化區": "D38",
        "永康區": "D39",
    },
    "E": {
        "鹽埕區": "E01",
        "鼓山區": "E02",
        "左營區": "E03",
        "楠梓區": "E04",
        "三民區": "E05",
        "新興區": "E06",
        "前金區": "E07",
        "苓雅區": "E08",
        "前鎮區": "E09",
        "旗津區": "E10",
        "小港區": "E11",
        "鳳山區": "E12",
        "林園區": "E13",
        "大寮區": "E14",
        "大樹區": "E15",
        "大社區": "E16",
        "仁武區": "E17",
        "鳥松區": "E18",
        "岡山區": "E19",
        "橋頭區": "E20",
        "燕巢區": "E21",
        "田寮區": "E22",
        "阿蓮區": "E23",
        "路竹區": "E24",
        "湖內區": "E25",
        "茄萣區": "E26",
        "永安區": "E27",
        "彌陀區": "E28",
        "梓官區": "E29",
        "旗山區": "E30",
        "美濃區": "E31",
        "六龜區": "E32",
        "甲仙區": "E33",
        "杉林區": "E34",
        "內門區": "E35",
        "茂林區": "E36",
        "桃源區": "E37",
        "那瑪夏區": "E38",
    },
}

TAIPEI_TOWN_CODE_BY_NAME = TOWN_CODE_BY_CITY_AND_NAME["A"]

PROJECT_NAME_ALIASES = {
    "吉祥?如藝": "吉祥・如藝",
    "崧?": "崧喆",
    "衡?": "衡岄",
}

DEFAULT_PROJECT_ALIAS_PATH = Path(__file__).resolve().parent.parent / "references" / "project-name-aliases.json"


def load_project_name_aliases(path: str | Path | None = None) -> dict[str, str]:
    aliases = dict(PROJECT_NAME_ALIASES)
    alias_path = Path(path) if path else DEFAULT_PROJECT_ALIAS_PATH
    if alias_path.exists():
        loaded = json.loads(alias_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Project alias file must contain a JSON object: {alias_path}")
        aliases.update({str(key): str(value) for key, value in loaded.items()})
    return aliases


DEFAULT_PROJECT_NAME_ALIASES = load_project_name_aliases()


@dataclass(frozen=True)
class DetailMatch:
    source_row: dict[str, Any]
    api_row: dict[str, Any]
    ratio: float


def _evp_bytes_to_key(password: bytes, salt: bytes, key_len: int, iv_len: int) -> tuple[bytes, bytes]:
    output = b""
    previous = b""
    while len(output) < key_len + iv_len:
        previous = hashlib.md5(previous + password + salt).digest()
        output += previous
    return output[:key_len], output[key_len : key_len + iv_len]


def _cryptojs_aes_ciphertext_base64(plaintext: str, passphrase: str = MOI_HOST) -> str:
    salt = os.urandom(8)
    key, iv = _evp_bytes_to_key(passphrase.encode("utf-8"), salt, 32, 16)
    payload = plaintext.encode("utf-8")
    pad_len = 16 - (len(payload) % 16)
    payload += bytes([pad_len]) * pad_len
    encryptor = Cipher(
        algorithms.AES(key),
        modes.CBC(iv),
        backend=default_backend(),
    ).encryptor()
    ciphertext = encryptor.update(payload) + encryptor.finalize()
    return base64.b64encode(b"Salted__" + salt + ciphertext).decode("ascii")


def _moi_query_token(plaintext: str) -> str:
    encrypted = _cryptojs_aes_ciphertext_base64(plaintext)
    return base64.b64encode(encrypted.encode("utf-8")).decode("ascii")


def _moi_json_dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _query_hash(plaintext: str) -> str:
    return hashlib.md5(plaintext.encode("utf-8")).hexdigest()


def make_sale_query_payload(
    *,
    city_code: str,
    town_code: str,
    roc_year: str,
    start_month: str,
    end_month: str | None = None,
    ptype: str = "2",
) -> dict[str, str]:
    return {
        "qryType": "sale",
        "city": city_code,
        "town": town_code,
        "ptype": ptype,
        "starty": roc_year,
        "startm": str(int(start_month)),
        "endy": roc_year,
        "endm": str(int(end_month or start_month)),
        "ftype": "",
        "p_build": "",
        "price_s": "",
        "price_e": "",
        "unit_price_s": "",
        "unit_price_e": "",
        "area_s": "",
        "area_e": "",
        "buildyear_s": "",
        "buildyear_e": "",
        "doorno": "",
        "pattern": "",
        "community": "",
        "floor": "",
        "build_s": "",
        "build_e": "",
        "rent_type": "",
        "rent_order": "",
        "p_unusual_yn": "",
        "p_unusualcode": "",
        "p_purpose": "",
        "urban": "",
        "nurban": "",
        "aa12": "",
        "QB41": "",
        "show_avg": "",
        "tmoney_unit": "1",
        "pmoney_unit": "1",
        "unit": "2",
    }


class MoiQueryPriceClient:
    def __init__(self, timeout: int = 30) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Referer": f"{MOI_BASE_URL}/jsp/index.jsp",
            }
        )

    def warm_up(self) -> None:
        response = self.session.get(f"{MOI_BASE_URL}/jsp/index.jsp", timeout=self.timeout)
        response.raise_for_status()

    def town_codes(self, city_code: str) -> dict[str, str]:
        response = self.session.get(
            f"{MOI_BASE_URL}/SERVICE/CITY/{city_code}/",
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            raise ValueError(f"Unexpected MOI city response: {type(data).__name__}")

        output: dict[str, str] = {}
        for item in data:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            code = str(item.get("code") or "").strip()
            if title and code:
                output[title] = code
        if not output:
            raise ValueError(f"MOI returned no town codes for city {city_code}.")
        return output

    def query_price(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        plaintext = _moi_json_dumps(payload)
        token = quote(_moi_query_token(plaintext), safe="")
        url = f"{MOI_BASE_URL}/SERVICE/QueryPrice/{_query_hash(plaintext)}?q={token}"
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            raise ValueError(f"Unexpected MOI QueryPrice response: {type(data).__name__}")
        return data


def normalize_text(value: Any, project_name_aliases: dict[str, str] | None = None) -> str:
    text = str(value or "").strip()
    aliases = DEFAULT_PROJECT_NAME_ALIASES if project_name_aliases is None else project_name_aliases
    text = aliases.get(text, text)
    return re.sub(r"\s+", "", text)


def normalize_money(value: Any) -> int | None:
    text = re.sub(r"[^\d.-]", "", str(value or ""))
    if not text:
        return None
    return int(round(float(text)))


def normalize_area(value: Any) -> float | None:
    text = re.sub(r"[^\d.-]", "", str(value or ""))
    if not text:
        return None
    return round(float(text), 2)


def normalize_ratio(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    number = normalize_area(text)
    if number is None:
        return None
    if "%" in text or number > 1:
        return round(number / 100, 4)
    return round(number, 4)


def parse_vendor_roc_date(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 7:
        return f"{int(digits[:3])}/{digits[3:5]}/{digits[5:7]}"
    if len(digits) == 8 and digits.startswith("0"):
        return f"{int(digits[1:4])}/{digits[4:6]}/{digits[6:8]}"
    return str(value or "").strip().lstrip("0")


def row_month(value: Any) -> tuple[str, str] | None:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) >= 5:
        return digits[:3], digits[3:5]
    return None


def api_total_price_10k(row: dict[str, Any]) -> int | None:
    price = normalize_money(row.get("tp") or row.get("tprice") or row.get("totalprice"))
    if price is None:
        return None
    if price > 100_000:
        return int(round(price / 10_000))
    return price


def api_total_area_ping(row: dict[str, Any]) -> float | None:
    return normalize_area(row.get("s"))


def is_same_transaction(
    source_row: dict[str, Any],
    api_row: dict[str, Any],
    project_name_aliases: dict[str, str] | None = None,
) -> bool:
    source_project = normalize_text(source_row.get("建案名稱"), project_name_aliases)
    api_project = normalize_text(api_row.get("bn"), project_name_aliases)
    if source_project != api_project:
        return False
    if normalize_text(source_row.get("棟及號"), {}) != normalize_text(api_row.get("bu"), {}):
        return False
    if parse_vendor_roc_date(source_row.get("交易日期")) != parse_vendor_roc_date(api_row.get("e")):
        return False

    source_price = normalize_money(source_row.get("總價(萬元)"))
    api_price = api_total_price_10k(api_row)
    if source_price is not None and api_price is not None and abs(source_price - api_price) > 1:
        return False

    source_area = normalize_area(source_row.get("總面積\n (坪)") or source_row.get("總面積 (坪)"))
    api_area = api_total_area_ping(api_row)
    if source_area is not None and api_area is not None and abs(source_area - api_area) > 0.05:
        return False

    return True


def find_detail_match(
    source_row: dict[str, Any],
    api_rows: Iterable[dict[str, Any]],
    project_name_aliases: dict[str, str] | None = None,
) -> DetailMatch | None:
    matches: list[DetailMatch] = []
    for api_row in api_rows:
        ratio = normalize_ratio(api_row.get("bs"))
        if ratio is None:
            continue
        if is_same_transaction(source_row, api_row, project_name_aliases):
            matches.append(DetailMatch(source_row=source_row, api_row=api_row, ratio=ratio))
    if len(matches) == 1:
        return matches[0]
    if matches:
        ratios = {match.ratio for match in matches}
        if len(ratios) == 1:
            return matches[0]
    return None
