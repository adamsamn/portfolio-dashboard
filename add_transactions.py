"""Add rows prepared by hand (from contract notes, tax certificates, statements)
to the "Transactions" tab of Myportfolio. Trading 212 CSVs use import_t212.py.

Usage (from the project folder):

    python add_transactions.py rows.csv --dry-run    # check and show, write nothing
    python add_transactions.py rows.csv              # append the new rows
    python add_transactions.py rows.csv --update     # also overwrite rows whose ID exists

rows.csv uses the Transactions headers (Date, Account, Type, Ticker, Units, Amount £, ...).
Only Date, Account, Type and Amount £ are always required; Ticker and Units are required
where the type needs them. Dates can be YYYY-MM-DD or DD/MM/YYYY. A blank ID is filled
in by the rule <Account>-<Type>-<YYYY-MM-DD>-<Ticker>-<amount>, or <Account>-ACC-<date>
and <Account>-EQ-<date> for accumulations and equalisation.

Checks before anything is written (the script stops on any error):
- known account and type; a valid date
- signs: buys add units and take cash, sells the opposite; accumulations move no cash
- duplicates: same ID, or same account, date, ticker, units and amount as a row on the sheet

Offline (used in a chat without credentials):
    python add_transactions.py rows.csv --offline --existing transactions.csv
  transactions.csv: the Transactions tab saved as CSV, headers included.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

import pandas as pd

from import_t212 import SHEET_COLUMNS, TAB, _num, _open_sheet

ACCOUNTS = {"T212", "T212 ISA", "II", "II ISA", "M&G", "IE", "Equiniti", "Ll"}
TYPES = {"Buy", "Sell", "Opening", "Dividend", "Interest", "Accumulation", "Equalisation",
         "Split", "Transfer in", "Deposit", "Withdrawal"}
NEEDS_TICKER = TYPES - {"Interest", "Deposit", "Withdrawal"}
NEEDS_UNITS = {"Buy", "Sell", "Opening", "Split", "Transfer in"}
NUMERIC = ["Units", "Amount £", "Price £", "Fees £", "WHT £", "Cost adj £"]


def _date(x) -> str | None:
    s = str(x).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in SHEET_COLUMNS:
        if c not in df.columns:
            df[c] = None
    df = df[SHEET_COLUMNS].astype(object)

    def blank(v):
        return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""

    for c in NUMERIC:
        df[c] = [None if blank(v) else _num(str(v).replace(",", "")) for v in df[c]]
    for c in set(SHEET_COLUMNS) - set(NUMERIC):
        df[c] = [None if blank(v) else str(v).strip() for v in df[c]]
    df = df.astype(object)
    return df.where(pd.notna(df), None)  # keep blanks as None, not NaN


def validate(rows: pd.DataFrame) -> list[str]:
    errors = []
    for i, r in rows.iterrows():
        where = f"row {i + 2}"
        d = _date(r["Date"]) if r["Date"] else None
        if r["Date"] and not d:
            errors.append(f"{where}: date {r['Date']!r} not understood")
        if not r["Date"] and r["Type"] != "Opening":
            errors.append(f"{where}: date missing")
        if r["Account"] not in ACCOUNTS:
            errors.append(f"{where}: unknown account {r['Account']!r}")
        if r["Type"] not in TYPES:
            errors.append(f"{where}: unknown type {r['Type']!r}")
        if r["Amount £"] is None:
            errors.append(f"{where}: Amount £ missing (use 0 if no cash moved)")
        if r["Type"] in NEEDS_TICKER and not r["Ticker"]:
            errors.append(f"{where}: Ticker missing")
        if r["Type"] in NEEDS_UNITS and r["Units"] is None:
            errors.append(f"{where}: Units missing")
        u, a = r["Units"], r["Amount £"]
        if r["Type"] in ("Buy", "Opening") and u is not None and a is not None and (u <= 0 or a > 0):
            errors.append(f"{where}: a {r['Type']} needs positive Units and a negative or zero Amount £")
        if r["Type"] == "Sell" and u is not None and a is not None and (u >= 0 or a < 0):
            errors.append(f"{where}: a Sell needs negative Units and a positive Amount £")
        if r["Type"] in ("Accumulation", "Equalisation") and (a or 0) != 0:
            errors.append(f"{where}: {r['Type']} moves no cash: Amount £ 0, the value goes in Cost adj £")
    return errors


def fill_ids(rows: pd.DataFrame) -> pd.DataFrame:
    rows = rows.copy()
    rows["Date"] = [(_date(d) if d else None) for d in rows["Date"]]
    rows["ID"] = [r["ID"] or default_id(r) for _, r in rows.iterrows()]
    rows = rows.astype(object)
    return rows.where(pd.notna(rows), None)  # blank dates stay None, not NaN


def default_id(r) -> str:
    """Same transaction -> same ID, so a document sent twice is caught."""
    if r["Type"] == "Accumulation":
        return f"{r['Account']}-ACC-{r['Date']}"
    if r["Type"] == "Equalisation":
        return f"{r['Account']}-EQ-{r['Date']}"
    return f"{r['Account']}-{r['Type']}-{r['Date']}-{r['Ticker'] or ''}-{r['Amount £']:.2f}"


def _key(r) -> tuple:
    return (r["Account"], _date(r["Date"]) if r["Date"] else None, r["Ticker"],
            None if r["Units"] is None else round(r["Units"], 6), round(r["Amount £"] or 0, 2))


def compare(rows: pd.DataFrame, sheet: pd.DataFrame):
    ids = set(sheet["ID"].dropna())
    keys = {_key(r): r["ID"] for _, r in sheet.iterrows()}
    new, updates, dup = [], [], []
    for _, r in rows.iterrows():
        if r["ID"] in ids:
            updates.append(r)
        elif _key(r) in keys:
            dup.append((r, keys[_key(r)]))
        else:
            new.append(r)
    return new, updates, dup


def _show(r) -> str:
    u = "" if r["Units"] is None else f"{r['Units']:g} units"
    return (f"  {r['Date'] or '(no date)'}  {r['Account']:<9} {r['Type']:<12} "
            f"{r['Ticker'] or '':<10} {u:<22} £{r['Amount £']:>11,.2f}  {r['ID']}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csv")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--update", action="store_true", help="overwrite rows whose ID is already on the sheet")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--existing", help="offline: the Transactions tab saved as CSV")
    a = p.parse_args(argv)

    rows = _clean(pd.read_csv(a.csv, dtype=str))
    errors = validate(rows)
    if errors:
        print("STOPPED, nothing written:\n" + "\n".join(errors))
        return 2
    rows = fill_ids(rows)

    if a.offline:
        sheet = _clean(pd.read_csv(a.existing, dtype=str)) if a.existing else _clean(pd.DataFrame())
        ws = None
    else:
        ws = _open_sheet().worksheet(TAB)
        sheet = _clean(pd.DataFrame(ws.get_all_records(numericise_ignore=["all"])))

    new, updates, dup = compare(rows, sheet)
    print(f"New rows: {len(new)}   Rows with an ID already on the sheet: {len(updates)}   "
          f"Same transaction under another ID: {len(dup)}")
    for r in new:
        print(_show(r))
    if updates:
        print("\nAlready on the sheet (written only with --update):")
        for r in updates:
            print(_show(r))
    if dup:
        print("\nSkipped, already on the sheet under another ID:")
        for r, other in dup:
            print(_show(r) + f"   (sheet ID {other})")

    if a.dry_run or a.offline:
        print("\nDry run: nothing written." if a.dry_run else "\nOffline: nothing written.")
        return 0
    to_update = updates if a.update else []
    if not new and not to_update:
        print("\nNothing to write.")
        return 0

    def values(r):
        return ["" if r[c] is None or pd.isna(r[c]) else r[c] for c in SHEET_COLUMNS]

    if new:
        ws.append_rows([values(r) for r in new], value_input_option="USER_ENTERED")
    if to_update:
        ids = ws.col_values(SHEET_COLUMNS.index("ID") + 1)
        last = chr(ord("A") + len(SHEET_COLUMNS) - 1)
        for r in to_update:
            n = ids.index(r["ID"]) + 1
            ws.update(f"A{n}:{last}{n}", [values(r)], value_input_option="USER_ENTERED")
    n_rows = len(ws.col_values(SHEET_COLUMNS.index("ID") + 1))
    ws.sort((1, "asc"), range=f"A2:{chr(ord('A') + len(SHEET_COLUMNS) - 1)}{n_rows}")
    print(f"\nWrote {len(new)} new rows and {len(to_update)} updates to '{TAB}', sorted by date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
