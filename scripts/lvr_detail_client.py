from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


MOI_HOST = "lvr.land.moi.gov.tw"
MOI_BASE_URL = f"https://{MOI_HOST}"
SQM_PER_PING = 3.305785

TAIPEI_TOWN_CODE_BY_NAME = {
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
}

PROJECT_NAME_ALIASES = {
    "吉祥?如藝": "吉祥・如藝",
    "崧?": "崧喆",
    "衡?": "衡岄",
}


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


def normalize_text(value: Any) -> str:
    text = str(value or "").strip()
    text = PROJECT_NAME_ALIASES.get(text, text)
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


def is_same_transaction(source_row: dict[str, Any], api_row: dict[str, Any]) -> bool:
    if normalize_text(source_row.get("建案名稱")) != normalize_text(api_row.get("bn")):
        return False
    if normalize_text(source_row.get("棟及號")) != normalize_text(api_row.get("bu")):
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


def find_detail_match(source_row: dict[str, Any], api_rows: Iterable[dict[str, Any]]) -> DetailMatch | None:
    matches: list[DetailMatch] = []
    for api_row in api_rows:
        ratio = normalize_ratio(api_row.get("bs"))
        if ratio is None:
            continue
        if is_same_transaction(source_row, api_row):
            matches.append(DetailMatch(source_row=source_row, api_row=api_row, ratio=ratio))
    if len(matches) == 1:
        return matches[0]
    return None
