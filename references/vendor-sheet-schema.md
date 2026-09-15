# Vendor Sheet Schema

## Independent City Spreadsheet

Each county or city has its own Google Spreadsheet. Every spreadsheet uses:

- Detail tab: `Data`
- Locale: `zh_TW`
- Time zone: `Asia/Taipei`
- 25 columns: `A:Y`
- Frozen header row
- Formula columns: `A:B` and `U:Y`
- Writable columns: `C:T`

The bundled `city-targets-top10.json` routes 21 cities to independent Spreadsheet IDs; a supplied target map can override it. Routing is not permission: the chosen Google credentials must have access. Never infer a missing city from another city's ID.

## Columns

| Column | Header | Policy |
| --- | --- | --- |
| A | 縣市 | Formula |
| B | 行政區 | Formula |
| C | 建物坐落 | Write from LVR |
| D | 棟及號 | Write from LVR |
| E | 建案名稱 | Write from LVR after alias correction |
| F | 交易日期 | Write from LVR |
| G | 總價(萬元) | Write from LVR |
| H | 單價\n (萬元/坪) | Write from LVR |
| I | 總面積\n (坪) | Write from LVR |
| J | 主建物佔比 | Official bulk field or QueryPrice `bs` |
| K | 型態 | Write from LVR |
| L | 樓別/樓高 | Write from LVR |
| M | 交易標的 | Write from LVR |
| N | 交易筆棟數 | Write from LVR |
| O | 建物格局 | Write from LVR |
| P | 車位總價\n (萬元) | Write from LVR |
| Q | 主要用途 | Write from LVR |
| R | 主要建材 | Write from LVR |
| S | 解約情形 | Write from LVR |
| T | 備註 | Write from LVR |
| U | 交易年月 | Formula |
| V | 單價 | Formula |
| W | 面積 | Formula |
| X | 樓層 | Formula |
| Y | 樓高 | Formula |

## Formula Anchors

The formulas start at row 2:

| Cell | Purpose |
| --- | --- |
| `Data!A2` | Fill the canonical target city name |
| `Data!B2` | Derive district from address |
| `Data!U2` | Derive trade month |
| `Data!V2` | Compute report unit price |
| `Data!W2` | Compute report area |
| `Data!X2` | Derive floor |
| `Data!Y2` | Derive total floors |

For top insertion, insert only `Data!C:T` cells at row 2, shift existing writable cells down, write the new payload, then restore and verify all seven formula anchors. Whole-row insertion can shift or break the formulas.

## Cloud Dedupe Range

Read `Data!A:G` and compare normalized values. Treat a candidate as an existing transaction when all of the following hold:

- D `棟及號`, F `交易日期`, and G `總價(萬元)` are equal.
- Either C `建物坐落` or E `建案名稱` is equal.

The same rule applies to duplicates within one candidate batch. Normal dedupe must not download `A:Y`.
