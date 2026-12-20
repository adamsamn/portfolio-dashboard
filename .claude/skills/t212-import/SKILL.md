---
name: t212-import
description: Import a Trading 212 CSV export into the Transactions tab of Adam's Myportfolio Google Sheet with import_t212.py. Use when he provides a T212 CSV, in VS Code or in chat.
---

<!-- Master copy: MyPortfolio/.claude/skills/t212-import/SKILL.md.
     After editing, save it to the Claude account again so the chat version matches. -->

# Trading 212 CSV import

The logic lives in one place only: `import_t212.py` in the MyPortfolio project. Never re-implement
the parsing by hand, and never edit the CSV to make it pass.

Spreadsheet: Myportfolio (its ID is `sheet_id` in `config.local.json` in the project
folder, which is not committed), tab `Transactions`
(sheetId 900100). Columns A to O: Date, Account, Type, Ticker, Units, Amount £, Price £, Fees £,
WHT £, Cost adj £, ISIN, Name, ID, Source, Notes.

## 1. Account

Ask which account the CSV is for, `T212` (general) or `T212 ISA`, unless Adam already said.
The CSV doesn't say. Never guess: ISA and general rows are taxed differently.

## 2a. On Adam's computer (VS Code, Claude Code or Copilot)

1. From the project folder: `python import_t212.py "<account>" "<csv path>" --dry-run`
2. Show Adam the output (see step 3) and ask whether to write.
3. After a yes: the same command without `--dry-run`.
4. Run the dry run again. It must report `New rows: 0` and `Interest months to update: 0`.

The script reads credentials from `.streamlit/secrets.toml` itself. Never open, print or copy
that file or `credentials.json`.

## 2b. In a chat without Adam's credentials (claude.ai)

1. Stage `import_t212.py` from the connected MyPortfolio folder
   (its path is in get_device_info) with device_stage_files, together with `config.local.json`.
   If the computer can't be reached, ask Adam to attach it. Don't use an old copy.
2. Read the sheet with the Google Sheets connector:
   - `Transactions!A1:O` with get_values -> `existing.csv` with columns ID, Amount, Account,
     Ticker, Units.
   - `Holdings!A1:E40` with get_spreadsheet, includeGridData, field
     `sheets.data.rowData.values.effectiveValue` (exact units). Rows 2 down to the first blank
     Provider (column A) only -> `holdings.csv` with Account, Ticker (strip any `LON:` prefix),
     Units, for T212 and T212 ISA.
3. Dry run, with the script and CSV in their own folder:
   `python3 -I import_t212.py "<account>" <csv> --offline --existing existing.csv --holdings holdings.csv --json out.json --dry-run`
4. After Adam's yes, write from `out.json`:
   - new rows: one update_spreadsheet `pasteData` (tab-delimited, `PASTE_NORMAL`) after the last
     data row, dates as `YYYY-MM-DD`, blank for None;
   - interest updates: overwrite Amount £ (F) and Notes (O) on the row with that ID (column M);
   - sort A2:O by Date ascending and extend the basic filter to the last row.
5. Read back, rebuild `existing.csv`, rerun the dry run: `New rows: 0`, `Interest months to update: 0`.

## 3. What to show before writing

New rows by type, each new row (date, type, ticker, units, £), interest months to update
(old £ -> new £), the unit check against Holdings, and how many rows were already on the sheet.
Explain any unit-check difference (usually Holdings not yet updated for a new trade). Ask in a
paragraph of its own whether to write. Nothing is written before a yes.

## If the script prints STOPPED

Write nothing. Explain in plain words: a missing column means T212 changed its export format;
an unknown action type needs a decision on how to record it. That decision goes into
KNOWN_ACTIONS or IGNORED_ACTIONS in `import_t212.py`, and Adam commits it.

## Rules

- The script is the source of truth. If it seems wrong, fix the script, don't work around it.
- Rows already on the sheet (same ID) are never written again.
- Cash balances and NS&I Premium Bonds aren't part of the log.
- T212 statements can show Adam's NI number; never repeat it.
