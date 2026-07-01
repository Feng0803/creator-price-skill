# Vendor Sheet Schema

## Workbook

- Google Sheet ID: user-provided with `--spreadsheet-id` or `LVR_VENDOR_SPREADSHEET_ID`
- Locale: `zh_TW`
- Time zone: `Asia/Taipei`
- Detail tabs: `Data` for 台北市, then `新北市`, `桃園市`, `新竹市`, `新竹縣`, `台中市`, `台南市`, `高雄市`
- Computed progress tab: `Progress`
- The known URL `gid=2033192305` points to the `創意家` tab, not `Data`.

## Important Tabs

| Tab | Role | Write Policy |
| --- | --- | --- |
| `Data` | Detail rows for 台北市 real-price-registration transactions | Insert new rows at top by shifting cells only in `C:T` |
| `新北市`, `桃園市`, `新竹市`, `新竹縣`, `台中市`, `台南市`, `高雄市` | City-specific detail rows using the same 25-column schema | Insert new rows at top by shifting cells only in `C:T` |
| `Progress` | `Data` rows after formula-based unique/sort | Do not write |
| `依行政區` | District summary | Do not write unless repairing formulas |
| `依個案` | Project summary | Do not write unless repairing formulas |
| Vendor tabs such as `創意家` | Vendor/project sales summaries | Do not write unless updating project metadata |
| `個案` | Project master list | Manual or explicit update only |
| `建照/總銷/基地面積` | Supplemental project metadata | Manual or explicit update only |

## Data Columns

Each detail tab has 25 columns, `A:Y`.

| Column | Header | Source |
| --- | --- | --- |
| A | 縣市 | Formula |
| B | 行政區 | Formula |
| C | 建物坐落 | Write from LVR |
| D | 棟及號 | Write from LVR |
| E | 建案名稱 | Write from LVR |
| F | 交易日期 | Write from LVR |
| G | 總價(萬元) | Write from LVR |
| H | 單價\n (萬元/坪) | Write from LVR |
| I | 總面積\n (坪) | Write from LVR |
| J | 主建物佔比 | Write from LVR/build detail if available |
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

## Formula Dependencies

Known live formula design:

| Cell | Purpose |
| --- | --- |
| `<TargetSheet>!A2` | `ARRAYFORMULA` fills city when project name exists |
| `<TargetSheet>!B2` | `ARRAYFORMULA` derives district from address |
| `<TargetSheet>!U2` | `ARRAYFORMULA` derives trade month from trade date |
| `<TargetSheet>!V2` | `ARRAYFORMULA` computes report unit price |
| `<TargetSheet>!W2` | `ARRAYFORMULA` computes report area |
| `<TargetSheet>!X2` | `ARRAYFORMULA` derives floor from `L` |
| `<TargetSheet>!Y2` | `ARRAYFORMULA` derives total floors from `L` |
| `Progress!A2` | `SORT(UNIQUE(Data!A2:Y),21,0)` |

## Writable Range And Top Insertion

For live updates, write only:

```text
<TargetSheet>!C:T
```

Never write `<TargetSheet>!A:B`, `<TargetSheet>!U:Y`, or `Progress`.

Default live update behavior:

1. Insert cells only in `<TargetSheet>!C:T` starting at row 2.
2. Shift existing `C:T` cells down.
3. Write new records into `<TargetSheet>!C2:T<n>`.
4. Verify or reset `<TargetSheet>!A2:B2` and `<TargetSheet>!U2:Y2` so the array formulas still reference row 2 ranges.

Do not insert entire sheet rows above row 2. Whole-row insertion can move the formula cells in `A2:B2` and `U2:Y2`, breaking the formula-driven columns.
Even when only `C:T` cells are inserted, Google Sheets can adjust neighboring array formula references. Treat shifted formulas such as `E83:E` as broken for this workflow and reset them to row 2 anchors.
