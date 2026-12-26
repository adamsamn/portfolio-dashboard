"""Trading 212 API -> Myportfolio (Transactions and Holdings tabs).

Used by the Streamlit page pages/T212_update.py. Two steps:
1. plan(...)  reads the API and the sheet and works out what would change
              (nothing is written);
2. apply(...) writes that plan to the sheet.

What it covers, for the "T212" and "T212 ISA" accounts:
- Transactions tab: trades, splits and dividends, with the same IDs as the CSV
  importer, so CSV exports remain a backup. Cash movements (deposits,
  withdrawals, card payments, interest) are left out on purpose.
- Holdings tab: cash (column G, date in V) and, where the units changed,
  units (E) and average cost (D). New positions, closed positions and sales
  missing from the Sold section are only reported, never written.

Keys live in .streamlit/secrets.toml (never committed):
    [t212_gia]  key = "..."  secret = "..."
    [t212_isa]  key = "..."  secret = "..."
"""
from __future__ import annotations

import base64
import re
import time
from datetime import date
from pathlib import Path

import requests

from import_t212 import SHEET_COLUMNS, TAB, TICKER_ALIASES, compare

HOST = "https://live.trading212.com"
API = HOST + "/api/v0/equity"
KEY_SECTIONS = {"T212": "t212_gia", "T212 ISA": "t212_isa"}
HISTORY_PAUSE = 3.1          # history endpoints allow 20 requests a minute
DIVIDEND_TYPES_OK = {"ORDINARY", "DIVIDEND", "BONUS", "INTEREST"}


class ApiError(Exception):
    pass


# ---------------------------------------------------------------- API client
def _secrets() -> dict:
    try:
        import tomllib
    except ModuleNotFoundError:  # Python < 3.11
        import tomli as tomllib
    with open(Path(__file__).parent / ".streamlit" / "secrets.toml", "rb") as f:
        return tomllib.load(f)


class Client:
    def __init__(self, account: str):
        s = _secrets().get(KEY_SECTIONS[account])
        if not s:
            raise ApiError(f"No [{KEY_SECTIONS[account]}] section with key and secret in secrets.toml")
        token = base64.b64encode(f"{s['key']}:{s['secret']}".encode()).decode()
        self.headers = {"Authorization": "Basic " + token}
        self.account = account

    def get(self, url: str):
        r = requests.get(url if url.startswith("http") else API + url,
                         headers=self.headers, timeout=30)
        if r.status_code == 429:                      # rate limited: wait once, retry
            time.sleep(10)
            r = requests.get(url if url.startswith("http") else API + url,
                             headers=self.headers, timeout=30)
        if r.status_code != 200:
            raise ApiError(f"{self.account}: HTTP {r.status_code} on {url.split('?')[0]}")
        return r.json()

    def history(self, path: str, since: str, date_of) -> list:
        """All items newer than `since` (YYYY-MM-DD). The API lists newest first."""
        items, url = [], f"{path}?limit=50"
        while url:
            page = self.get(url)
            batch = page.get("items", [])
            items += batch
            if not batch or min(str(date_of(i) or "9999")[:10] for i in batch) < since:
                break
            url = page.get("nextPagePath")
            if url:
                url = HOST + url
                time.sleep(HISTORY_PAUSE)
        time.sleep(HISTORY_PAUSE)
        return [i for i in items if str(date_of(i) or "")[:10] >= since]


# ---------------------------------------------------------------- tickers
def strip_api_ticker(t: str) -> str:
    """'GDGBl_EQ' -> 'GDGB', 'FB_US_EQ' -> 'FB'."""
    return re.sub(r"[a-z]?(_[A-Z]{2})?_EQ$", "", t or "")


def holdings_ticker(b) -> str:
    t = str(b).split(":")[-1]
    return TICKER_ALIASES.get(t, t)


# ---------------------------------------------------------------- API -> log rows
def _row(account, source, **kw) -> dict:
    row = {c: None for c in SHEET_COLUMNS}
    row.update({"Account": account, "Source": source})
    row.update(kw)
    return row


def transaction_rows(client: Client, account: str, since: str, isin_ticker: dict):
    """Trade, split and dividend rows from the API history since `since`,
    plus a list of items to review."""
    source = f"T212 API, imported {date.today().isoformat()}"
    rows, review = [], []
    ticker = lambda isin, api_t: isin_ticker.get(isin) or strip_api_ticker(api_t)

    for it in client.history("/history/orders", since, lambda i: (i.get("fill") or {}).get("filledAt")):
        o, f = it.get("order") or {}, it.get("fill")
        if not f:                                     # order never filled
            continue
        w = f.get("walletImpact") or {}
        inst = o.get("instrument") or {}
        qty, net = float(f["quantity"]), float(w.get("netValue") or 0)
        common = dict(Date=f["filledAt"][:10], Ticker=ticker(inst.get("isin"), o.get("ticker")),
                      ISIN=inst.get("isin"), Name=inst.get("name"))
        fees = round(sum(abs(float(t.get("quantity") or 0)) for t in w.get("taxes") or []), 2) or None
        if f.get("type") == "TRADE":
            buy = o.get("side") == "BUY"
            rows.append(_row(account, source, **common, Type="Buy" if buy else "Sell",
                             Units=qty, **{"Amount £": -net if buy else net,
                                           "Price £": round(net / abs(qty), 6) if qty else None,
                                           "Fees £": fees}, ID=f"EOF{f['id']}"))
        elif f.get("type") == "STOCK_SPLIT":
            opening = qty > 0
            rows.append(_row(account, source, **common, Type="Split", Units=qty, **{"Amount £": 0},
                             ID=f"EOF{f['id']}-{'open' if opening else 'close'}",
                             Notes="Stock split; total cost unchanged"))
        else:
            review.append(f"{account}: {f.get('type')} for {common['Ticker']} on {common['Date']} "
                          "is not handled automatically; record it by hand.")

    for it in client.history("/history/dividends", since, lambda i: i.get("paidOn")):
        inst = it.get("instrument") or {}
        t = ticker(inst.get("isin"), it.get("ticker"))
        day, amount = str(it["paidOn"])[:10], round(float(it["amount"]), 2)
        kind = str(it.get("type", ""))
        if kind.replace("_MANUFACTURED_PAYMENT", "") not in DIVIDEND_TYPES_OK:
            review.append(f"{account}: {kind} payment of £{amount} from {t} on {day} "
                          "is not recorded automatically (it may change the CGT cost).")
            continue
        rows.append(_row(account, source, Date=day, Type="Dividend", Ticker=t, ISIN=inst.get("isin"),
                         Name=inst.get("name"), **{"Amount £": amount},
                         ID=f"{account}-Dividend-{day}-{t}-{amount:.2f}",
                         Notes=f"API type {kind}; withholding tax not provided by the API"))

    # Cash movements are not imported: deposits, withdrawals (which include card
    # payments) and transfers are not needed, and cash interest comes from
    # Trading 212's annual statement instead (ISA interest is tax-free anyway).
    return rows, review


# ---------------------------------------------------------------- reading the sheet
def _serial_to_iso(v) -> str | None:
    try:
        return date.fromordinal(date(1899, 12, 30).toordinal() + int(float(v))).isoformat()
    except (TypeError, ValueError):
        return None


def read_sheet(book) -> dict:
    tx = book.worksheet(TAB)
    recs = tx.get_all_records(numericise_ignore=["all"])
    num = lambda v: float(str(v).replace(",", "")) if str(v).strip() not in ("", "None") else None
    existing = {r["ID"]: (num(r.get("Amount £")), r.get("Notes", "")) for r in recs}
    isin_ticker, last_date = {}, {}
    for r in recs:
        if r["Account"] in KEY_SECTIONS and r.get("ISIN"):
            isin_ticker.setdefault(r["ISIN"], r["Ticker"])
        if r["Account"] in KEY_SECTIONS and r["Date"]:
            d = "-".join(reversed(r["Date"].split("/"))) if "/" in r["Date"] else r["Date"]
            last_date[r["Account"]] = max(last_date.get(r["Account"], ""), d)

    hws = book.worksheet("Holdings")
    grid = hws.get_values("A1:Y", value_render_option="UNFORMATTED_VALUE")
    current, sold, i = [], [], 1
    while i < len(grid) and grid[i] and grid[i][0] not in ("", None):   # rows 2.. until the Total row
        current.append((i + 1, grid[i] + [""] * 25))
        i += 1
    for j in range(i, len(grid)):                                      # the Sold section further down
        r = (grid[j] + [""] * 25)
        if r[0] in KEY_SECTIONS and r[1]:
            sold.append((holdings_ticker(r[1]), r[0], _serial_to_iso(r[20])))
    return dict(tx=tx, hws=hws, existing=existing, isin_ticker=isin_ticker,
                last_date=last_date, current=current, sold=sold)


# ---------------------------------------------------------------- the plan
def plan(book) -> dict:
    s = read_sheet(book)
    out = dict(new=[], updates=[], conflicts=[], dup=0, cash=[], units=[], notices=[], review=[])
    for account in KEY_SECTIONS:
        client = Client(account)

        # Cash
        summary = client.get("/account/summary")
        c = summary.get("cash") or {}
        cash = round(sum(float(c.get(k) or 0) for k in ("availableToTrade", "reservedForOrders", "inPies")), 2)
        cash_row = next((n for n, r in s["current"] if r[0] == account and r[2] == "Cash"), None)
        if cash_row:
            old = next(r[6] for n, r in s["current"] if n == cash_row)
            out["cash"].append(dict(account=account, row=cash_row, old=old, new=cash))
        else:
            out["notices"].append(f"{account}: no 'Cash' row in Holdings; cash £{cash:,.2f} not written.")
        time.sleep(1)

        # Positions vs Holdings
        positions = {}
        listing = client.get("/positions")
        if isinstance(listing, dict):
            listing = listing.get("items", [])
        for p in listing:
            inst = p.get("instrument") or {}
            t = s["isin_ticker"].get(inst.get("isin")) or strip_api_ticker(inst.get("ticker"))
            positions[t] = p
        rows = {holdings_ticker(r[1]): (n, r) for n, r in s["current"]
                if r[0] == account and r[1] and r[2] != "Cash"}
        for t, p in positions.items():
            qty = float(p["quantity"])
            cost = float((p.get("walletImpact") or {}).get("totalCost") or 0)
            if t not in rows:
                out["notices"].append(f"NEW: {account} holds {qty:g} {t} ({(p.get('instrument') or {}).get('name')}, "
                                      f"cost £{cost:,.2f}) but it is not in Holdings.")
                continue
            n, r = rows[t]
            try:
                held = float(r[4])
            except (TypeError, ValueError):
                held = None
            if held is None or abs(held - qty) > 1e-6:
                fee = r[5] if isinstance(r[5], (int, float)) and r[5] else 0
                d = f"=({cost:.2f}-F{n})/{qty:g}" if fee else f"={cost:.2f}/{qty:g}"
                out["units"].append(dict(account=account, ticker=t, row=n, old=held, new=qty, cost=cost, d=d))
        for t, (n, r) in rows.items():
            if t not in positions:
                out["notices"].append(f"CLOSED: {account} no longer holds {t} (Holdings row {n}); "
                                      "move it to the Sold section.")

        # Transactions
        last = s["last_date"].get(account, "2000-01-01")
        since = last[:8] + "01"                       # from the start of the last month logged
        tx_rows, review = transaction_rows(client, account, since, s["isin_ticker"])
        out["review"] += review
        new, updates, dup, conflicts = compare(tx_rows, s["existing"])
        out["new"] += new
        out["updates"] += updates
        out["conflicts"] += conflicts
        out["dup"] += len(dup)

        # Sales that closed a position but are missing from the Sold section
        for r in new:
            if r["Type"] == "Sell" and r["Ticker"] not in positions:
                if not any(t == r["Ticker"] and a == account and d == r["Date"] for t, a, d in s["sold"]):
                    out["notices"].append(f"SOLD: {account} sold all {r['Ticker']} on {r['Date']}; "
                                          "it is not yet in the Sold section of Holdings.")
    out["_sheet"] = s
    return out


# ---------------------------------------------------------------- writing
def apply(p: dict) -> str:
    s = p["_sheet"]
    tx, hws = s["tx"], s["hws"]
    if p["new"]:
        values = [["" if r[c] is None else r[c] for c in SHEET_COLUMNS] for r in p["new"]]
        tx.append_rows(values, value_input_option="USER_ENTERED")
    if p["updates"]:
        ids = tx.col_values(SHEET_COLUMNS.index("ID") + 1)
        for u in p["updates"]:
            n = ids.index(u["ID"]) + 1
            tx.update_cell(n, SHEET_COLUMNS.index("Amount £") + 1, u["Amount £"])
            tx.update_cell(n, SHEET_COLUMNS.index("Notes") + 1, u["Notes"])
    if p["new"]:
        last = len(tx.col_values(SHEET_COLUMNS.index("ID") + 1))
        tx.sort((1, "asc"), range=f"A2:O{last}")

    today = date.today().isoformat()
    data = []
    for c in p["cash"]:
        data += [{"range": f"G{c['row']}", "values": [[c["new"]]]},
                 {"range": f"V{c['row']}", "values": [[today]]}]
    for u in p["units"]:
        data += [{"range": f"D{u['row']}", "values": [[u["d"]]]},
                 {"range": f"E{u['row']}", "values": [[u["new"]]]}]
    if data:
        hws.batch_update(data, value_input_option="USER_ENTERED")
    return (f"Transactions: {len(p['new'])} new rows, {len(p['updates'])} interest updates. "
            f"Holdings: {len(p['cash'])} cash figures, {len(p['units'])} unit changes.")
