# Portfolio Dashboard

Interactive Streamlit dashboard for tracking a personal investment portfolio
sourced from a Google Sheet. Pulls live data via the Google Sheets API,
cleans and categorizes positions, and renders a series of breakdowns and
time-series charts using Plotly.

## Features

- Syncs with a Google Sheet via service-account API access.
- Charts total portfolio value over time from the "History" tab, which a
  weekly Google Apps Script fills (this app only reads it).
- Cleans raw text and currency strings into numeric values, filters out sold
  positions, and groups holdings by Provider, Asset Class, and ISA status.
- Pie charts for asset-class allocation, ISA vs. non-ISA split, equity
  weights, and a line chart for total value over time.

## Project structure

```
MyPortfolio/
├── Googlesheets.py                  # Streamlit app (entry point)
├── requirements.txt                 # Python dependencies
├── README.md
├── .gitignore
└── .streamlit/
    └── secrets.toml.example         # Template — copy to secrets.toml
```

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Create a Google Cloud service account

1. Go to <https://console.cloud.google.com/>, create a project (or pick an
   existing one).
2. Enable the **Google Sheets API** for the project.
3. Under *IAM & Admin → Service Accounts*, create a new service account.
4. Open the service account, go to *Keys → Add Key → Create new key →
   JSON*. A JSON file will download — keep it private.

### 3. Share your sheet with the service account

Open your Google Sheet, click **Share**, and add the service account's
`client_email` (it looks like
`name@your-project.iam.gserviceaccount.com`) as an Editor.

### 4. Configure secrets

Copy the template:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Open `.streamlit/secrets.toml` and fill in the values from the JSON file
you downloaded in step 2 — every field maps 1:1. Also set `sheet_id` to
the long string in your sheet's URL between `/d/` and `/edit`.

The real `secrets.toml` is gitignored and stays on your machine only.

## Running

```bash
streamlit run Googlesheets.py
```

Streamlit will open the dashboard at `http://localhost:8501`.

## Sheet schema expectations

The first sheet (`sheet1`) should have these columns at minimum:

| Column | Notes |
| --- | --- |
| Provider | Broker / platform name (e.g. T212, Vanguard) |
| Asset Class | Stocks, Cash, Fixed income, etc. |
| Company | Position name (used for the equities pie chart) |
| Initial Cost | Numeric (or currency string — gets cleaned) |
| Current Value | Numeric |
| P/L £ | Numeric |
| Weight | Percentage (e.g. "12.5%") |
| Date Sold | Blank for active positions |
| # of Shares | Numeric |
| Price bought £ | Numeric |

A second tab named `History` holds the weekly total values (columns `Date`
and `Total Value`). It is written by a Google Apps Script in the sheet; the
app only reads it for the chart.

## Security notes

- `credentials.json` and `.streamlit/secrets.toml` are gitignored. They
  must never be committed.
- If you ever expose a service-account key in a public repo, revoke it
  immediately in Google Cloud Console (*IAM → Service Accounts → Keys*)
  and generate a fresh one.
- Don't add screenshots of the dashboard with real values to the repo.
- If you add Jupyter notebooks, clear cell outputs before committing —
  outputs may contain real portfolio numbers.

## Importing Trading 212 transactions

`import_t212.py` adds a Trading 212 CSV export to the **Transactions** tab.

```
python import_t212.py "T212 ISA" path/to/export.csv --dry-run   # preview, writes nothing
python import_t212.py "T212 ISA" path/to/export.csv             # write new rows
```

Use `"T212"` for the general account. Rows already on the sheet are skipped (matched on ID),
so overlapping exports are safe. The script stops without writing if the CSV is missing a
column it needs or contains an action type it doesn't know.

## Adding rows from broker documents

`add_transactions.py` adds rows prepared from contract notes, tax certificates or statements
(II, II ISA, M&G, IE, Equiniti) to the **Transactions** tab. It checks each row (account, type,
date, signs), skips duplicates, and sorts the tab by date after writing.

```
python add_transactions.py rows.csv --dry-run
python add_transactions.py rows.csv            # add --update to overwrite rows whose ID exists
```
