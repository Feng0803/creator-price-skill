# LVR Field Mapping

## Official Files

The MOI ZIP contains CSV files whose names follow this pattern:

```text
<city_code>_lvr_land_<kind_code>.csv
```

For this workbook's supported city tabs:

| Code | Meaning |
| --- | --- |
| `a` / `A` | 臺北市 -> `Data` |
| `f` / `F` | 新北市 -> `新北市` |
| `h` / `H` | 桃園市 -> `桃園市` |
| `o` / `O` | 新竹市 -> `新竹市` |
| `j` / `J` | 新竹縣 -> `新竹縣` |
| `b` / `B` | 臺中市 -> `台中市` |
| `d` / `D` | 臺南市 -> `台南市` |
| `e` / `E` | 高雄市 -> `高雄市` |
| `b` | 預售屋 |

Use `a_lvr_land_b.csv` records by default unless the user asks for another city or data type. For non-Taipei updates, pass both `--city-code` and the matching update target sheet.

## Useful Official Fields

| Category | Official Fields | Usage |
| --- | --- | --- |
| Identity/dedupe | `鄉鎮市區`, `土地位置建物門牌`, `棟及號`, `建案名稱`, `交易年月日`, `總價元` | Identify unique transactions |
| Price/area | `總價元`, `單價元平方公尺`, `建物移轉總面積平方公尺`, `車位總價元` | Compute vendor amount and area columns |
| Reporting dimensions | `建物型態`, `移轉層次`, `總樓層數`, `交易標的`, `交易筆棟數`, `主要用途`, `主要建材`, `解約情形`, `備註` | Fill `Data!K:T` |
| Layout | `建物現況格局-房`, `建物現況格局-廳`, `建物現況格局-衛` | Build `建物格局` |

## Mapping To Vendor Data

| Vendor Header | Official Field Or Rule |
| --- | --- |
| `縣市` | `_縣市代碼` maps to the selected supported city; formula column in Google Sheet |
| `行政區` | `鄉鎮市區`; formula column in Google Sheet |
| `建物坐落` | `土地位置建物門牌`, remove leading supported city name such as `臺北市`, `台北市`, `新北市`, `桃園市`, `新竹市`, `新竹縣`, `臺中市`, `台中市`, `臺南市`, `台南市`, or `高雄市` |
| `棟及號` | `棟及號` |
| `建案名稱` | `建案名稱`, apply known aliases if needed |
| `交易日期` | `交易年月日`, format as ROC-style `0YYY/MM/DD` |
| `總價(萬元)` | `總價元 / 10000` |
| `單價\n (萬元/坪)` | `單價元平方公尺 * 3.305785 / 10000` |
| `總面積\n (坪)` | `建物移轉總面積平方公尺 / 3.305785` |
| `主建物佔比` | Official main-building-area ratio if present; otherwise official MOI QueryPrice `bs`; leave blank when no official value exists |
| `型態` | `建物型態` |
| `樓別/樓高` | Parsed `移轉層次/總樓層數` |
| `交易標的` | `交易標的` |
| `交易筆棟數` | `交易筆棟數` |
| `建物格局` | `<房>房<廳>廳<衛>衛` |
| `車位總價\n (萬元)` | `車位總價元 / 10000` |
| `主要用途` | `主要用途` |
| `主要建材` | `主要建材` |
| `解約情形` | `解約情形` |
| `備註` | `備註` |
| `交易年月` | First 5 digits of `交易年月日`; formula column in Google Sheet |
| `單價` | Same as `單價\n (萬元/坪)`; formula column in Google Sheet |
| `面積` | `(總價(萬元) - 車位總價(萬元)) / 單價`; formula column in Google Sheet |
| `樓層` | Parsed from `移轉層次`; formula column in Google Sheet |
| `樓高` | Parsed from `總樓層數`; formula column in Google Sheet |

## Business Dedupe Key

Use this key before appending to the vendor sheet:

```text
縣市 + 行政區 + 建案名稱 + 建物坐落 + 棟及號 + 交易日期 + 總價(萬元)
```

This avoids duplicate imports while still allowing multiple same-day project transactions. When reading a Google-exported XLSX, formula-derived city or district cached values may be missing or differ from the official district string. Within an already selected city tab, also compare the compact stable key `建案名稱 + 建物坐落 + 棟及號 + 交易日期 + 總價(萬元)`, normalizing numeric prices such as `1810` and `1810.0` to the same value.

## Main Building Ratio

Current pre-sale files do not reliably include `主建物面積`, and the MOI ZIP may not provide a matching `<city>_lvr_land_b_build.csv`. Therefore the updater cannot compute `主建物佔比` directly from official pre-sale bulk rows in the general case.

Use only official sources:

1. If a record contains a direct main-building-area field, compute `主建物面積 / 建物移轉總面積平方公尺`, rounded to 4 decimals.
2. Otherwise, fetch MOI QueryPrice rows with `scripts/fetch_lvr_details.py` and use the official `bs` value.
3. If QueryPrice has no matching row or the official `bs` value is blank, leave `主建物佔比` blank.

Do not backfill from existing vendor workbook rows, and do not invent ratios for unmatched rows.

## Known Alias Corrections

Apply project-name corrections before building dedupe keys and before writing rows. Keep the machine-readable mapping in `references/project-name-aliases.json`.

If a project name still contains `?` after applying that mapping, stop and ask the user for the correct official-to-corrected name pair before uploading. This prevents duplicate rows when an older sheet row already uses the corrected name.

| Official | Corrected |
| --- | --- |
| `吉祥?如藝` | `吉祥・如藝` |
| `崧?` | `崧喆` |
| `衡?` | `衡岄` |
