# MyPortfolio

Adam's personal investment tracker: a Google Sheet ("Myportfolio") and this Python project.
Claude Code reads this file at the start of each session. Any other assistant: read it first.

## Files

- `Googlesheets.py`: Streamlit dashboard. Reads the sheet; never writes the History tab
  (the Apps Script `appendHoldingsValue` is the only writer, weekly).
- `import_t212.py`: imports Trading 212 CSV exports into the Transactions tab.
- `add_transactions.py`: adds rows prepared from broker documents (contract notes, tax
  certificates) to the Transactions tab. Reuses helpers from `import_t212.py`.
- `.claude/skills/`: step-by-step procedures (`t212-import`, `portfolio-documents`).
  Also read by GitHub Copilot.

## Never

- Open, print, copy or commit `credentials.json` or `.streamlit/secrets.toml`. Scripts read them.
- Commit or push. Adam reviews the diff and commits himself.
- Write to the sheet without a dry run shown to Adam and his yes.

## The sheet

- Tabs: Holdings, Watchlist, History, Portfolio, Bitmine, Budget, Loan, Scrape, Direct debit,
  Transactions.
- **Holdings** is maintained by hand. Current holdings are rows 2 down to the Total row
  (first blank Provider); the sold section is below. `J37` is the named range `PortfolioTotal`.
- **Transactions** (one row per transaction) is for tax and for checking Holdings; Holdings does
  not depend on it. Columns: Date, Account, Type, Ticker, Units, Amount £, Price £, Fees £, WHT £,
  Cost adj £, ISIN, Name, ID, Source, Notes.
  - Amount £: cash into the account (+) or out (-). Units: + bought, - sold.
  - Cost adj £: changes CGT cost with no cash (accumulations +, equalisation -, transfers in).
  - ID: broker reference where there is one; used to skip duplicates.
  - Only Date, Account, Type, Ticker, Units and Amount £ are needed for a row typed by hand.
  - Not in the log: cash balances, NS&I Premium Bonds.

## Accounts

`T212`, `T212 ISA`, `II` (Interactive Investor), `II ISA`, `IE`, `M&G`, `Ll`, `Equiniti`, `NS&I`.
A name containing "ISA" is an ISA; all others are general (taxable) accounts.
II and II ISA are separate accounts with different tax treatment.

## Tax context (UK)

- CGT: £3,000 annual exempt amount; holdings of the same asset across all general accounts
  form one Section 104 pool; same-day and 30-day matching rules apply.
- Accumulation units: the accumulated interest is taxable income and adds to CGT cost;
  equalisation reduces cost.
- Gilts are CGT-free. ISAs are outside CGT and income tax.
