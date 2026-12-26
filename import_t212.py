"""Import a Trading 212 CSV export into the "Transactions" tab of Myportfolio.

Usage (from the project folder):

    python import_t212.py "T212 ISA" path/to/export.csv --dry-run   # show, write nothing
    python import_t212.py "T212 ISA" path/to/export.csv             # write new rows
    python import_t212.py "T212" path/to/export.csv                 # general account

What it does, in order:
1. Checks the CSV has the columns it relies on. Stops if any is missing.
2. Checks every "Action" is one it knows (KNOWN_ACTIONS) or deliberately
   ignores (IGNORED_ACTIONS). Stops on anything new, so a new kind of
   transaction is never guessed at or silently dropped.
3. Turns each row into the Transactions-tab format. All £ amounts come from
   the "Total" column, which T212 already gives in GBP (this avoids the
   inverted exchange rates and the GBX/100 problem).
4. Skips rows whose ID is already on the sheet, so overlapping exports are safe.
   Cash interest is one row per account per month. If a month is already on
   the sheet with a different total, it is updated only when this CSV covers
   every day the sheet's row covers; otherwise it is reported as NOT WRITTEN,
   so a part-month export can never wipe out interest already recorded.
   Export whole months to avoid this.
5. Prints a summary and a unit check against the Holdings tab.

Offline mode (used when Claude runs it in chat, where it has no credentials):
    python import_t212.py "T212 ISA" export.csv --offline \
        --existing existing.csv --holdings holdings.csv --json out.json
  existing.csv: columns ID,Amount,Account,Ticker,Units,Notes (from the Transactions tab)
  holdings.csv: columns Account,Ticker,Units (from the Holdings tab)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ACCOUNTS = {"T212", "T212 ISA"}

# Columns used below. If T212 renames or drops one, the import stops.
REQUIRED_COLUMNS = [
    "Action", "Time (UTC)", "ISIN", "Ticker", "Name", "No. of shares",
    "Price / share", "Total", "ID",
]
# Optional columns: present only when the export contains that kind of row.
OPTIONAL_COLUMNS = [
    "Notes", "Withholding tax", "Currency (Withholding tax)",
    "Currency conversion fee",
]

# T212 action -> Type on the Transactions tab
KNOWN_ACTIONS = {
    "Market buy": "Buy",
    "Limit buy": "Buy",
    "Stop buy": "Buy",
    "Market sell": "Sell",
    "Limit sell": "Sell",
    "Stop sell": "Sell",
    "Dividend (Dividend)": "Dividend",
    "Stock split open": "Split",
    "Stock split close": "Split",
    "Deposit": "Deposit",
    "Withdrawal": "Withdrawal",
    "Transfer in": "Transfer in",
    "Interest on cash": "Interest",
}
# Actions that are deliberately left out of the log (card spending etc.).
IGNORED_ACTIONS = {"Card debit", "Spending cashback"}

SHEET_COLUMNS = [
    "Date", "Account", "Type", "Ticker", "Units", "Amount £", "Price £",
    "Fees £", "WHT £", "Cost adj £", "ISIN", "Name", "ID", "Source", "Notes",
]
TAB = "Transactions"

# Holdings-tab ticker -> Trading 212 ticker, where the two differ.
# Used only for the unit check.
TICKER_ALIASES = {"NNO2": "NOV"}


class ImportError_(Exception):
    """Raised when the CSV doesn't look the way the importer expects."""


# ---------------------------------------------------------------- parsing
def _num(x):
    """Return a float, or None for blanks/NaN."""
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


def _text(x):
    return x if isinstance(x, str) and x.strip() else None


def check_format(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ImportError_(
            f"The CSV is missing these columns: {missing}. "
            "Trading 212 may have changed its export format. Nothing was imported."
        )
    unknown = sorted(set(df["Action"].dropna()) - set(KNOWN_ACTIONS) - IGNORED_ACTIONS)
    if unknown:
        raise ImportError_(
            f"The CSV contains action types the importer doesn't know: {unknown}. "
            "Decide how each should be recorded and add it to KNOWN_ACTIONS or "
            "IGNORED_ACTIONS. Nothing was imported."
        )


def parse_csv(path: str | Path, account: str) -> tuple[list[dict], str]:
    """Return (rows, source label). Rows use the SHEET_COLUMNS keys."""
    if account not in ACCOUNTS:
        raise ImportError_(f"Account must be one of {sorted(ACCOUNTS)}, not {account!r}.")
    df = pd.read_csv(path)
    check_format(df)
    for c in OPTIONAL_COLUMNS:
        if c not in df.columns:
            df[c] = None

    df = df[df["Action"].isin(KNOWN_ACTIONS)].copy()
    df["date"] = df["Time (UTC)"].astype(str).str[:10]
    first, last = df["date"].min(), df["date"].max()
    source = f"T212 CSV {first} to {last}, imported {date.today().isoformat()}"

    rows: list[dict] = []

    def add(**kw):
        row = {c: None for c in SHEET_COLUMNS}
        row.update({"Account": account, "Source": source})
        row.update(kw)
        rows.append(row)

    # Cash interest: one row per calendar month (T212 credits it daily).
    interest = df[df["Action"] == "Interest on cash"]
    for month, g in interest.groupby(interest["date"].str[:7]):
        add(Date=g["date"].max(), Type="Interest",
            **{"Amount £": round(g["Total"].astype(float).sum(), 2)},
            ID=f"{account}-INT-{month}",
            Notes=f"Interest on cash, {len(g)} daily credits, "
                  f"{g['date'].min()} to {g['date'].max()}")

    for _, r in df[df["Action"] != "Interest on cash"].iterrows():
        typ = KNOWN_ACTIONS[r["Action"]]
        units = _num(r["No. of shares"])
        total = _num(r["Total"])
        if total is None:
            raise ImportError_(f"Row with no Total: {r['Action']} {r['Ticker']} {r['date']}")
        fee = _num(r["Currency conversion fee"])
        rid = _text(r["ID"]) or f"{account}-{typ}-{r['date']}-{r['Ticker']}-{total:.2f}"
        common = dict(Date=r["date"], Type=typ, Ticker=_text(r["Ticker"]),
                      ISIN=_text(r["ISIN"]), Name=_text(r["Name"]), ID=rid)
        note = _text(r["Notes"])

        if typ in ("Buy", "Sell"):
            sign = 1 if typ == "Buy" else -1
            add(**common, Units=sign * units, **{
                "Amount £": -sign * total,          # buys are cash out
                "Price £": round(total / units, 6),  # includes any FX fee
                "Fees £": fee}, Notes=note)
        elif typ == "Dividend":
            wht_local = _num(r["Withholding tax"]) or 0
            wht_gbp = None
            if wht_local > 0:
                # Total is net in GBP; shares x price/share is net in local
                # currency, so the ratio converts the tax into GBP.
                net_local = units * _num(r["Price / share"])
                wht_gbp = round(total * wht_local / net_local, 2)
                note = f"Withholding tax {wht_local} {r['Currency (Withholding tax)']}"
            add(**common, **{"Amount £": total, "WHT £": wht_gbp}, Notes=note)
        elif typ == "Split":
            is_open = "open" in r["Action"]
            add(**{**common, "ID": rid + ("-open" if is_open else "-close")},
                Units=units if is_open else -units, **{"Amount £": 0},
                Notes="Stock split; total cost unchanged")
        elif typ == "Transfer in":
            add(**common, Units=units, **{
                "Amount £": 0, "Price £": round(total / units, 6),
                "Cost adj £": total},
                Notes=f"Transferred in at cost £{total:.2f}; check original purchase date")
        elif typ in ("Deposit", "Withdrawal"):
            add(Date=r["date"], Type=typ, ID=rid, Notes=note,
                **{"Amount £": total if typ == "Deposit" else -abs(total)})

    rows.sort(key=lambda x: (x["Date"], x["Type"]))
    return rows, source


# ---------------------------------------------------------------- comparing
_RANGE = re.compile(r"(\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})")


def _interest_range(notes) -> tuple | None:
    """The first and last credit dates recorded in an interest row's Notes."""
    m = _RANGE.search(str(notes or ""))
    return (m.group(1), m.group(2)) if m else None


def compare(rows: list[dict], existing: dict[str, tuple]) -> tuple[list, list, list, list]:
    """Split parsed rows into (new, interest_updates, already_there, conflicts).

    existing maps ID -> (Amount £, Notes) for the rows already on the sheet.
    A monthly interest row is only replaced when this CSV covers every day the
    sheet's row covers; otherwise replacing it would lose interest, so the
    month is reported as a conflict and left alone (export the whole month).
    """
    new, updates, dup, conflicts = [], [], [], []
    for r in rows:
        if r["ID"] not in existing:
            new.append(r)
            continue
        old_amount, old_notes = existing[r["ID"]]
        if r["Type"] != "Interest" or abs((old_amount or 0) - r["Amount £"]) <= 0.005:
            dup.append(r)
            continue
        old_rng, new_rng = _interest_range(old_notes), _interest_range(r["Notes"])
        covers = (old_rng and new_rng and new_rng[0] <= old_rng[0] and new_rng[1] >= old_rng[1])
        # An old row without dates is safe to replace only by a total from the 1st of the month
        from_month_start = (not old_rng and new_rng and new_rng[0].endswith("-01")
                            and new_rng[0][:7] == r["ID"][-7:])
        if covers or from_month_start:
            updates.append({**r, "old Amount £": old_amount})
        else:
            conflicts.append({**r, "old Amount £": old_amount,
                              "old range": "unknown dates" if not old_rng else " to ".join(old_rng)})
    return new, updates, dup, conflicts


def unit_check(all_rows: list[dict], holdings: dict[tuple, float], account: str) -> list:
    """Units per ticker from the log vs the Holdings tab, for one account."""
    log = {}
    for r in all_rows:
        if r["Account"] == account and r.get("Units") not in (None, ""):
            k = r["Ticker"]
            log[k] = log.get(k, 0) + float(r["Units"])
    held = {t: u for (a, t), u in holdings.items() if a == account}
    out = []
    for t in sorted(set(log) | set(held)):
        lu, hu = round(log.get(t, 0), 6), round(held.get(t, 0), 6)
        if abs(lu - hu) > 1e-3:
            out.append((t, lu, hu))
    return out


def summary(new, updates, dup, source, conflicts=()) -> str:
    lines = [f"Source: {source}",
             f"New rows: {len(new)}   Interest months to update: {len(updates)}   "
             f"Already on sheet: {len(dup)}"]
    if new:
        counts = pd.Series([r["Type"] for r in new]).value_counts().to_dict()
        lines.append("New by type: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        lines.append("Net cash in new rows: £{:,.2f}".format(sum(r["Amount £"] or 0 for r in new)))
        lines.append("")
        for r in new:
            u = "" if r["Units"] is None else f"{r['Units']:g} units"
            lines.append(f"  {r['Date']}  {r['Type']:<11} {r['Ticker'] or '':<6} "
                         f"{u:<20} £{r['Amount £']:>10,.2f}")
    for u in updates:
        lines.append(f"  update {u['ID']}: £{u['old Amount £']:.2f} -> £{u['Amount £']:.2f}")
    for c in conflicts:
        lines.append(f"  NOT WRITTEN {c['ID']}: the sheet has £{c['old Amount £']:.2f} "
                     f"({c['old range']}); this CSV has £{c['Amount £']:.2f} "
                     f"({_interest_range(c['Notes'])[0]} to {_interest_range(c['Notes'])[1]}). "
                     "Export the whole month and import it again.")
    return "\n".join(lines)


# ---------------------------------------------------------------- Google Sheets
def _open_sheet():
    try:
        import tomllib
    except ModuleNotFoundError:  # Python < 3.11
        import tomli as tomllib  # pyright: ignore[reportMissingImports]
    import gspread
    from google.oauth2.service_account import Credentials

    with open(Path(__file__).parent / ".streamlit" / "secrets.toml", "rb") as f:
        info = dict(tomllib.load(f)["gcp_service_account"])
    sheet_id = info.pop("sheet_id")
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return gspread.authorize(creds).open_by_key(sheet_id)


def _read_sheet(book):
    ws = book.worksheet(TAB)
    recs = ws.get_all_records(numericise_ignore=["all"])
    existing, log = {}, []
    for r in recs:
        amt = _num(str(r.get("Amount £", "")).replace(",", ""))
        existing[r["ID"]] = (amt, r.get("Notes", ""))
        units = _num(str(r.get("Units", "")).replace(",", ""))
        log.append({"Account": r["Account"], "Ticker": r["Ticker"], "Units": units})
    # Current holdings only: rows from 2 down to the first blank Provider
    # (the Total row). The sold section further down is left out.
    hold = {}
    values = book.worksheet("Holdings").get_values(
        "A2:E", value_render_option="UNFORMATTED_VALUE")
    for r in values:
        if not r or r[0] in ("", None):
            break
        if len(r) > 4 and r[0] in ACCOUNTS and r[1]:
            u = _num(r[4])
            if u is not None:
                hold[(r[0], _holdings_ticker(r[1]))] = u
    return ws, existing, log, hold


def _holdings_ticker(t) -> str:
    t = str(t).split(":")[-1]
    return TICKER_ALIASES.get(t, t)


def _write(ws, new, updates):
    if new:
        values = [["" if r[c] is None else r[c] for c in SHEET_COLUMNS] for r in new]
        ws.append_rows(values, value_input_option="USER_ENTERED")
    if updates:
        ids = ws.col_values(SHEET_COLUMNS.index("ID") + 1)
        col = SHEET_COLUMNS.index("Amount £") + 1
        for u in updates:
            ws.update_cell(ids.index(u["ID"]) + 1, col, u["Amount £"])
            ws.update_cell(ids.index(u["ID"]) + 1, SHEET_COLUMNS.index("Notes") + 1, u["Notes"])


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("account", choices=sorted(ACCOUNTS))
    p.add_argument("csv")
    p.add_argument("--dry-run", action="store_true", help="show what would change; write nothing")
    p.add_argument("--offline", action="store_true", help="don't connect to Google Sheets")
    p.add_argument("--existing", help="offline: CSV with ID,Amount from the Transactions tab")
    p.add_argument("--holdings", help="offline: CSV with Account,Ticker,Units from Holdings")
    p.add_argument("--json", help="write the new rows and updates to this JSON file")
    a = p.parse_args(argv)

    try:
        rows, source = parse_csv(a.csv, a.account)
    except ImportError_ as e:
        print(f"STOPPED: {e}")
        return 2

    if a.offline:
        existing, log, hold = {}, [], {}
        if a.existing:
            ex = pd.read_csv(a.existing, dtype=str).fillna("")
            notes = ex["Notes"] if "Notes" in ex.columns else [""] * len(ex)
            existing = {i: (_num(a.replace(",", "")), n)
                        for i, a, n in zip(ex["ID"], ex["Amount"], notes)}
            if "Units" in ex.columns:
                log = [{"Account": r.Account, "Ticker": r.Ticker,
                        "Units": _num(r.Units.replace(",", ""))} for r in ex.itertuples()]
        if a.holdings:
            h = pd.read_csv(a.holdings)
            hold = {(r.Account, _holdings_ticker(r.Ticker)): float(r.Units)
                    for r in h.itertuples()}
        ws = None
    else:
        book = _open_sheet()
        ws, existing, log, hold = _read_sheet(book)

    new, updates, dup, conflicts = compare(rows, existing)
    print(summary(new, updates, dup, source, conflicts))

    if hold:
        diffs = unit_check(log + new, hold, a.account)
        print("\nUnit check vs Holdings tab: " + ("all match" if not diffs else ""))
        for t, lu, hu in diffs:
            print(f"  {t}: log {lu:g}, Holdings {hu:g}")

    if a.json:
        Path(a.json).write_text(json.dumps({"new": new, "updates": updates,
                                            "conflicts": conflicts,
                                            "columns": SHEET_COLUMNS}, indent=1))

    if a.dry_run or a.offline:
        print("\nDry run: nothing written." if a.dry_run else "\nOffline: nothing written.")
        return 0
    if not new and not updates:
        print("\nNothing to write.")
        return 0
    _write(ws, new, updates)
    print(f"\nWrote {len(new)} new rows and {len(updates)} interest updates to '{TAB}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
