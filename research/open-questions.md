# Open questions

Rules in this experiment that were set on thin evidence, with the month to look at each
one again. The monthly research run reads this file (see `PLAYBOOK.md`, step 6).

How the monthly run uses it:

- For every question whose "Look again" month has arrived, add a section to that month's
  write-up: the evidence gathered so far, what it points to, and a recommendation.
- The owner decides. Do not change a rule, a setting or a targets file because of a
  question here. A proposed change follows the playbook's rule-change step.
- After the owner decides, update the entry in the next pull request: the decision, its
  date, and the next month to look again. Move settled entries to *Decided*.
- Add a new question when a run finds one. Give it a month, not "later".
- Tax reasoning uses the owner's tax situation, which the monthly run is given privately.
  Never write personal details about the owner in this repository.

Live trading is planned to start in February 2027. Months below assume that. If the start
moves, move the months with it.

## Selling

### 1. Should a dropped holding that is in profit be sold once it is a year old?

- **Now:** yes (`tax_aware` in `SELL_POLICY`).
- **The alternative:** sell dropped holdings only at a loss and keep the winners.
- **What decides it:** whether a sleeve's new picks beat the holdings they replace by
  more than the tax costs. A December 2026 simulation (300 ten-year runs) put the
  break-even at roughly half a point a year at a 15% long-term rate, and at about zero
  at a 0% rate. With picks 3 points a year better, selling was worth about 7% over ten
  years; with picks 3 points worse, it cost about 8%.
- **Second simulation, December 21, 2026:** 300 ten-year paths resampled from real
  monthly returns of 381 S&P 500 companies, 2005 to 2026. With no edge assumed, keeping
  winners beat selling them by about 9% of the active sleeves when each stock kept its
  own 22-year average return, and by about 1% when every stock was given the same
  average. With picks 3 points a year better, the two rules tied in the first version
  and selling won by about 8% in the second. The first version knows which companies
  turned out to be long-run winners, so the truth is between the two.
- **Evidence to gather:** `research/dropped-holdings.md`, which tracks each dropped
  winner against its sleeve. Also the owner's long-term rate for the year.
- **Look again:** August 2027 (six months of data, no decision). Decide in January 2028,
  before the first live shares turn a year old in February 2028. Then every January.

### 2. Should a dropped holding that is at a loss be sold at once?

- **Now:** yes.
- **The alternative:** give it time to recover (the owner's instinct), for example 12 months.
- **What decides it:** whether sold losers go on to beat the sleeve they left. In the
  same simulation, keeping losers gained about 1% over ten years if they outran the
  market by 3 points a year for three years, and lost about 3% if they lagged by 3
  points for one year. The loss is a tax deduction either way.
- **Second simulation, December 21, 2026:** on the resampled real returns, keeping
  losers lost 1% to 3% of the active sleeves in both versions. It came out about even
  only when the holdings dropped were the weakest of the last six months. In Kenneth
  French's data for all US stocks, 1927 to 2026, the tenth of stocks with the worst
  prior-year return went on to earn -0.9% a year against about 10% for the middle.
- **Evidence to gather:** from the first sale on, list every loser the bot sold in
  `research/dropped-holdings.md`: date, sale price, price now, and the sleeve's NAV
  change over the same dates.
- **Look again:** August 2027 (first look). Decide in February 2028 with 12 months of
  sales, or earlier if 20 or more sold losers exist and their average is clearly ahead
  of their sleeves. Then every February.

### 3. How fast do the sleeves really turn over?

- **Now:** unknown. The simulations assumed 5% of holdings replaced per month, taken
  from a five-year replay of the Pelosi rule.
- **Evidence to gather:** names dropped and added per sleeve per run (already in every
  write-up).
- **Look again:** August 2027. If the real rate is far from 5%, rerun the sell-rule
  simulation with it before questions 1 and 2 are decided.

## Taxes

### 4. Which tax rates apply to the owner this year?

- **Now:** the bot keeps a tally per calendar year in `ledger.json` (`tax`) and in the
  README: realized short-term gain, realized long-term gain, dividends, number of sales.
- **Evidence to gather:** the tally, and the current year's IRS thresholds, looked up
  fresh each time. Do not use thresholds from memory.
- **Look again:** every January, for the year just ended and the year ahead. Also in any
  month where the year's dividends plus net realized gains have grown by more than $500
  since the last time this was reported.

## Sleeve design

### 5. Should inverse_cramer get an equal share instead of $25 of every $325?

- **Now:** $25. The owner asked in December 2026; the recommendation was to wait.
- **Evidence to gather:** its live NAV against the other sleeves, and whether two
  independent reads of the Quiver page agree at each refresh.
- **Look again:** June 2027, after the second quarterly refresh.

### 6. Is our inverse_cramer rule close enough to Autopilot's?

- **Now:** mentions from the last 90 days, the 20 largest companies, equal weight,
  refreshed every three months. Autopilot uses $1,000 per mention and does not publish
  its window; its named holdings in December 2026 did not overlap ours.
- **Evidence to gather:** Autopilot's named holdings at each refresh, next to ours.
- **Look again:** every refresh (March, June, September, December). In June 2027,
  consider weighting by number of mentions.

### 7. Is the pelosi sleeve's mix right?

- **Now:** half pooled House filings (Pelosi, Cisneros, Wasserman Schultz, Crenshaw;
  net purchases over three years, top 10) and half Autopilot's published Pelosi Tracker+
  holdings. The 50/50 split was an assumption. Pelosi leaves Congress in January 2027,
  so her filings stop. Ro Khanna is left out because his filings are scans.
- **Evidence to gather:** whether Autopilot names the politicians it moves to; how old
  its newest full holdings list is; which members on our list still file.
- **Look again:** March 2027, once her last filings can have arrived. Then every six
  months. Every month, say how old Autopilot's full list is.

### 8. ww3: where does the defense revenue share come from?

- **Now:** the model's general knowledge, which is 30 of the 100 score points.
- **The fix:** fixed numbers per company from annual reports, kept in `research_data.py`.
- **Look again:** January 2027. Propose it as that run's one rule change.

### 9. grok_style: is one sector too much of the sleeve?

- **Now:** no cap, as in the Grok white paper. The first run came out 54% technology
  and chips.
- **Evidence to gather:** the largest sector's share, reported every run.
- **Look again:** August 2027, or sooner if one sector is above 60% for three runs in a
  row.

### 10. Is each sleeve worth keeping?

- **Now:** all six run. The diversification sleeve is the baseline.
- **Evidence to gather:** each sleeve's NAV against diversification, from the README table.
- **Look again:** August 2027 (report only). Decide in February 2028 with a full year.
  Then every February.

### 11. ww3: re-score every month or every quarter?

- **Now:** monthly, with a top-20 buffer.
- **Look again:** February 2028, with a year of turnover figures.

### 13. Should every current holding get a second-pass report?

- **Now:** the playbook says to write reports for the 60 highest first-pass scores. The
  January 2027 run also wrote reports for two current holdings outside those 60 (MA and
  MCK); both then scored inside the 30 best and stayed. That run's first pass was a
  written rubric applied to every row by script, then adjusted by hand.
- **The alternative:** keep to the 60, so a holding outside them has no report and leaves
  its sleeve.
- **What decides it:** the turnover rule keeps a holding while its report is among the 30
  best. The first pass is a coarse screen, so dropping a holding on it adds turnover the
  rule was written to avoid.
- **Evidence to gather:** each run, the holdings that fell outside the first-pass 60 and
  where their reports then ranked.
- **Look again:** February 2027.

## Before live trading (February 2027)

### 12. Parts of the pipeline not yet proven

- Real paper fills, and whether every ticker can be bought in fractions (first ticked
  run, December 2026).
- Whether the scheduled monthly run can open its own pull request (first run January 1,
  2027).
- How the bot behaves on a live account that already had deposits or positions. Untested.
  Use an empty account, or test this first.
- **Look again:** January 2027 run. Report the state of each item.

## Decided

- **Losses only taken against gains (a tax-tally gate on selling losers):** no, December
  2026. A net loss is deductible against other income up to $3,000 a year and the rest
  carries forward, so it does not need a matching gain. Reopen under question 4 if the
  owner has no income for the deduction to reduce.
- **Energy stocks in ww3:** no, the owner's decision of December 20, 2026. Do not
  propose it again unless the owner asks.
