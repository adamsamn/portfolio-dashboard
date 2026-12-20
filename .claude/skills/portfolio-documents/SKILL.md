---
name: portfolio-documents
description: Add rows to the Transactions tab of Adam's Myportfolio Google Sheet from a broker document (contract note, statement, tax certificate, corporate action) for II, II ISA, M&G, IE or Equiniti, using add_transactions.py.
---

<!-- Master copy: MyPortfolio/.claude/skills/portfolio-documents/SKILL.md.
     After editing, save it to the Claude account again so the chat version matches. -->

# Broker documents into the Transactions log

Trading 212 CSVs go through the `t212-import` skill instead. Writing to the sheet always goes
through `add_transactions.py`, which checks the rows and catches duplicates.

Spreadsheet: Myportfolio (its ID is `sheet_id` in `config.local.json` in the project
folder, which is not committed), tab `Transactions`
(sheetId 900100). Columns A to O: Date, Account, Type, Ticker, Units, Amount £, Price £, Fees £,
WHT £, Cost adj £, ISIN, Name, ID, Source, Notes.

Sign conventions: Amount £ is cash into the account (+) or out (-): buys negative; sells,
dividends and interest positive. Units + for buys, - for sells. Cost adj £ changes CGT cost
without moving cash (accumulations +, equalisation -, transfers in at cost).

## Steps

1. **Read the whole document,** every page, including anything shown only as an image.

2. **Account:** `II`, `II ISA`, `M&G`, `IE`, `Equiniti`, `Ll`. A name with "ISA" is an ISA; the others
   are general accounts. Decide from the document's wording; if unclear, ask. Never guess.
   Don't repeat account numbers or NI numbers anywhere.

3. **Read the sheet** (Transactions tab) for the tickers already used and any row this document
   confirms or corrects.

4. **Prepare `rows.csv`** with the Transactions headers. One row per transaction:
   - **Contract note:** Buy or Sell. Date = trade date (settlement date in Notes). Units, Price £,
     Fees £ (commission, stamp duty, PTM levy); Amount £ = net total on the note. A commission
     refunded as a trading credit: Fees blank, say so in Notes.
   - **Tax certificate / income statement:**
     - accumulation: `Accumulation`, Amount £ 0, Cost adj £ = the amount, one row per date;
     - equalisation: `Equalisation`, Amount £ 0, Cost adj £ negative;
     - income paid as cash: `Dividend` or `Interest`, Amount £ = amount paid;
     - for ISA accounts only if Adam asks (no tax effect).
   - **Corporate action:** two `Split` rows, old units out (negative), new units in (positive),
     Amount £ 0, ratio in Notes.
   - **Correction of a row already on the sheet** (estimated date, cost, ISIN): give the row the
     existing ID and the corrected values; remove "estimated" / "to confirm" from Notes; Source =
     this document. It is written with `--update`.
   - **Ticker:** reuse the ticker on the sheet for that ISIN (e.g. `RL ST FI`, `RL MM`, `TN28`,
     `CSH2`). For a new holding, propose one and ask Adam.
   - **ISIN:** from the document, or from the SEDOL (UK: `GB00` + SEDOL + check digit, say so).
     If uncertain, leave blank.
   - **ID:** contract notes `<broker>-<contract number>` (e.g. `II-JCGCD2`). Otherwise leave it
     blank: the script fills it (`<Account>-ACC-<date>`, `<Account>-EQ-<date>`, or
     `<Account>-<Type>-<date>-<Ticker>-<amount>`).
   - **Source:** e.g. `II contract note JCGCD2`, `II tax certificate 2026/27`.

5. **Dry run.**
   - On Adam's computer: `python add_transactions.py rows.csv --dry-run` (add `--update` for corrections).
   - In a chat without credentials: stage `add_transactions.py` and `import_t212.py` from
     the connected MyPortfolio folder (path in get_device_info), with `config.local.json`, into one folder, save the
     Transactions tab (connector get_values `Transactions!A1:O`) as `transactions.csv`, and run
     `python3 add_transactions.py rows.csv --offline --existing transactions.csv` from that folder.

6. **If it prints STOPPED,** fix `rows.csv` (it says which row and why) and run again.

7. **Show and ask.** The rows to add, the rows to update (old -> new), anything skipped as a
   duplicate, and anything uncertain or tax-relevant: share class or ISIN doubts, missing
   accumulations, refunded fees, inferred dates. Ask in a paragraph of its own whether to write.

8. **Write after a yes.**
   - On Adam's computer: the same command without `--dry-run`. The script appends, updates and
     sorts by date.
   - In chat: write the new rows with the connector's update_spreadsheet `pasteData`
     (tab-delimited, `PASTE_NORMAL`, after the last data row, dates `YYYY-MM-DD`); overwrite
     corrected rows in place (matched on column M); sort A2:O by Date; extend the basic filter.

9. **Check.** Run the dry run again: `New rows: 0`. Then compare the holding's units in the log
   with the Holdings tab (current holdings: rows 2 down to the first blank Provider) and mention
   any difference. This skill never changes the Holdings tab.

## Rules

- Never fill a gap with an estimate silently: mark it in Notes and tell Adam.
- Cash balances and NS&I Premium Bonds aren't part of the log.
