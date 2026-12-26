---
name: holdings-rows
description: Add a new position to, or move a closed position into the Sold section of, the Holdings tab of Adam's Myportfolio Google Sheet, e.g. from the NEW / CLOSED / SOLD notices of the T212 update page.
---

<!-- Master copy: MyPortfolio/.claude/skills/holdings-rows/SKILL.md.
     After editing, save it to the Claude account again so the chat version matches. -->

# Holdings rows: new and closed positions

Spreadsheet: Myportfolio, ID in `config.local.json` (`sheet_id`), tab `Holdings`.
Never change a row without showing Adam the exact change first and getting a yes.

## Layout

- **Current section:** row 2 down to the first row with a blank Provider (A), which is the
  **Total** row (row 37 at the time of writing). Totals there use `SUM(x2:x<last>)`, O is
  `=SUM(O2:O<last>)`, X is a SUMPRODUCT; the row below has the "Capital gains" SUMIFS.
  The Total row's J cell is the named range `PortfolioTotal`, used by the weekly Apps Script.
- **Sold section:** further down, ending with its own Total row (sums `F41:F<last>`, I, J, R).
- Columns: A Provider, B ticker (`LON:XXXX`, `NASDAQ:XXX`, `NYSE:XXX`, `VIE:XXX`; funds use a
  web link), C name, D price bought £ per unit, E units, F dealing charge, G cost, H notes or
  yield, I dividends received, J value, K P/L, L price £, M total return, N 1-day %, O weight,
  P asset class, Q price sold, R profit, S return, T return if not sold, U date sold,
  V date bought, W OCF, X annualised return, Y website (price fallback).
- Asset classes (P): Stocks, Fixed income, Commodities, Cash. ISA vs general is decided by the
  Provider name ("ISA" in it).

## Formulas for row n (copy the style of existing rows)

- D: plain price, or `=<total cost>/<units>` when the price isn't round (keep the total visible).
- G `=Dn*En+Fn`, J `=Ln*En`, K `=Jn-Gn`, M `=((Ln*En)+In)/Gn-1`,
  N `=GOOGLEFINANCE(Bn, "changepct")/100`, X
  `=IF(Un=0,(1+Mn)^(365/(today()-Vn))-1,(1+Mn)^(365/(Un-Vn))-1)`.
- O (current rows only): `=Jn/$J$<Total row>`.
- L, by how the instrument is quoted (check the price GOOGLEFINANCE returns against the broker):
  - London, quoted in pence: `=GOOGLEFINANCE(Bn, "price")/100`
  - London, quoted in pounds: `=GOOGLEFINANCE(Bn, "price")`
  - US: `=GOOGLEFINANCE(Bn, "price")*GOOGLEFINANCE("CURRENCY:USDGBP")`; euro: same with EURGBP
  - Funds with no exchange ticker: copy the AJ Bell / Fidelity IMPORTXML formula of an existing
    fund row (e.g. row 3), with the AJ Bell link in B and the Fidelity link in Y.
  - If the same instrument already has a row in another account, use `=L<that row>`.
- Sold rows also get Q (`=<net proceeds>/<units>`), R `=Qn*En+In-(Gn)`, S `=Rn/Gn`,
  T `=Ln/Qn-1`, U (date sold). Sold rows have no O, no P and no N.

## Adding a new position

1. Get the facts: account, ticker and exchange, name, units, total cost (from the T212 update
   page, the Transactions tab or the contract note), date bought, asset class, OCF for funds/ETFs
   (from the factsheet; ask Adam if unsure).
2. Insert one row **above the last current holding row** (not directly above the Total row),
   so the Total row's SUM ranges grow to include it. Copy the format of a neighbouring row.
3. Fill A to X as above.
4. Show Adam the row (each cell) and wait for a yes. Then write it.
5. Check: the new row's L gives a sensible £ price; the Total row's ranges now end one row lower;
   O weights still add up to 100%.

## Moving a closed position to Sold

1. Find the current row and the sale(s) in the Transactions tab (date, units, net proceeds).
2. Insert one row in the Sold section **above its last row**, so its Total row's ranges grow.
   Copy the format of an existing sold row.
3. Copy A to L, V, W from the current row (keep D, E, F, I as they were: cost and dividends),
   then add Q, R, S, T, U and X as above; leave O, P and N empty.
4. Delete the current row.
5. A **partial sale** is two changes: reduce E (and keep D) on the current row, and add a Sold row
   for the units sold, with F and I split between the two in proportion to the units.
6. Show Adam both changes and wait for a yes. Then write them.
7. Check: R on the new sold row equals the gain or loss the broker reports (for T212, the
   CSV "Result" or the API's realised P/L), and both Total rows' ranges still cover their rows.

## Rules

- One position at a time; never rebuild or re-sort the tab.
- Never change the Total rows' formulas except to fix a range that no longer covers its rows.
- If anything doesn't fit this layout (e.g. a new account, a currency not covered above), ask.
