# LVR Field Mapping

## Official Files And Cities

The MOI ZIP uses `<city_code>_lvr_land_<kind_code>.csv`. Use kind `b` for pre-sale transactions.

| Code | City | Code | City |
| --- | --- | --- | --- |
| A | 台北市 | B | 台中市 |
| C | 基隆市 | D | 台南市 |
| E | 高雄市 | F | 新北市 |
| G | 宜蘭縣 | H | 桃園市 |
| I | 嘉義市 | J | 新竹縣 |
| K | 苗栗縣 | M | 南投縣 |
| N | 彰化縣 | O | 新竹市 |
| P | 雲林縣 | Q | 嘉義縣 |
| T | 屏東縣 | U | 花蓮縣 |
| V | 台東縣 | W | 金門縣 |
| X | 澎湖縣 | Z | 連江縣 |

The official source may spell `台` as `臺`. Normalize the city name before looking up the independent Spreadsheet target. Every target uses the `Data` tab; the city code no longer selects a tab in a shared workbook.

## Vendor Mapping

Columns `A:B` and `U:Y` are formulas in Google Sheets. The updater writes only `C:T`.

| Vendor column | Official field or rule |
| --- | --- |
| 縣市 | Selected city from the city code; formula column |
| 行政區 | `鄉鎮市區`; formula column |
| 建物坐落 | `土地位置建物門牌`, with the leading city removed |
| 棟及號 | `棟及號` |
| 建案名稱 | `建案名稱`, after applying the project-name alias map |
| 交易日期 | `交易年月日`, formatted as ROC-style `0YYY/MM/DD` |
| 總價(萬元) | `總價元 / 10000` |
| 單價 (萬元/坪) | `單價元平方公尺 * 3.305785 / 10000` |
| 總面積 (坪) | `建物移轉總面積平方公尺 / 3.305785` |
| 主建物佔比 | A direct official main-building-area field when available; otherwise QueryPrice `bs` |
| 型態 | `建物型態` |
| 樓別/樓高 | Parsed from `移轉層次` and `總樓層數` |
| 交易標的 | `交易標的` |
| 交易筆棟數 | `交易筆棟數` |
| 建物格局 | Combine `建物現況格局-房`, `建物現況格局-廳`, and `建物現況格局-衛` |
| 車位總價 (萬元) | `車位總價元 / 10000` |
| 主要用途 | `主要用途` |
| 主要建材 | `主要建材` |
| 解約情形 | `解約情形` |
| 備註 | `備註` |
| 交易年月 | First five digits of `交易年月日`; formula column |
| 單價 | Same normalized unit-price value; formula column |
| 面積 | `(總價 - 車位總價) / 單價`; formula column |
| 樓層 | Parsed from `移轉層次`; formula column |
| 樓高 | Parsed from `總樓層數`; formula column |

## Cloud Dedupe

Treat a candidate as already present when:

```text
棟及號 + 交易日期 + 總價(萬元) are equal
AND
(建物坐落 is equal OR 建案名稱 is equal)
```

Apply the same rule to duplicates within the candidate batch. All fields are in `Data!A:G`; read only that range from the target city's Spreadsheet, filter candidates locally, and send only cloud-new rows to QueryPrice and the write step. Normalize harmless Google display differences before comparison: Unicode width, surrounding whitespace, address whitespace and `臺/台`, ROC/Gregorian date separators, and numeric commas or trailing decimal zeros. Do not remove project-name punctuation or other identity-bearing characters. The SQLite row hash remains useful for source-history tracking, but it is not the final cloud dedupe authority.

## Main-Building Ratio

The pre-sale bulk CSV does not always contain a usable main-building area. Use only official values:

1. If a direct main-building-area field exists, divide it by `建物移轉總面積平方公尺` and round to four decimals.
2. Otherwise, query the MOI QueryPrice service with `scripts/fetch_lvr_details.py` and use `bs`.
3. If no official match exists, leave the value blank.

Town codes are loaded at runtime from the official `/SERVICE/CITY/<cityCode>/` endpoint. Do not maintain a guessed, incomplete town-code table for all 22 cities.

## Project-Name Aliases

Apply `references/project-name-aliases.json` before deduplication. If a project name still contains `?`, keep uploads blocked and run the automatic web-research procedure in `references/project-alias-resolution.md`. Ask the user only if the evidence remains ambiguous or conflicting. Correct aliases improve the E-column fallback match when an address changes between releases.
