# Research run playbook

Instructions for the scheduled Claude run that writes `targets/*.json`. The run does
research and writes files. It never places orders, never touches Alpaca, and never
handles keys. `portfolio_bot.py` trades the files later, on the owner's side, after
the owner approves them.

These portfolios are outputs of an experiment's fixed rules. They are not advice.
Say so at the top of every run summary.

## What is copied and what is ours

| Strategy | Copied from a published method | Ours |
| --- | --- | --- |
| grok_style | Grok white paper: score S&P 500 companies 1–100 from news, fundamentals and macro; keep the top 30; the model picks 15 assets and weights; monthly; no position cap | Claude does the scoring, in two passes; Yahoo headlines; a subset of the paper's Yahoo fields |
| claude_style | Public descriptions only: about 15 holdings, research per stock, a builder, an auditor, size limits, a thesis that can be proven wrong | Every number and prompt, including the 20% cap and monthly timing |
| ww3 | Theme only: defense and aerospace | Universe list, rubric, weights, schedule |
| pelosi_autopilot | The holdings and weights Autopilot shows publicly for its Pelosi Tracker+ | Equal split of the unnamed remainder; the bot mixes this file 50/50 with its own tally of House filings |
| inverse_cramer | Autopilot's rules: Quiver's Cramer tracker, mentions tagged Bearish, Sell or Trim, top 20 by market cap, quarterly | 90-day lookback; equal weights instead of $1,000 per mention |

## Every run

1. Install what the script needs: `pip install -r requirements-research.txt`.
2. Write a 150-word macro note from a web search of this week's US market news:
   rates, inflation, growth, policy, geopolitics. Use it in every scoring step.
3. Do the strategies below that are due.
4. Write each result to `targets/<name>.json` in this exact shape:

   ```json
   {
     "computed_on": "2026-12-20",
     "weights": {"NVDA": 0.08, "SPY": 0.10},
     "sell_now": [],
     "holdings": [
       {"symbol": "NVDA", "weight": 0.08, "score": 84,
        "thesis": "one or two sentences", "wrong_if": "a specific, checkable condition"}
     ]
   }
   ```

   Weights sum to 1. Symbols are US-listed tickers in Alpaca's format (`BRK.B`).
   `sell_now` is normally empty; see *Turnover*.
5. Review: read `performance/history.csv` and report each sleeve's NAV change since the
   last research run. Check last month's `wrong_if` conditions against the new data.
   Report the year's tax tally from the `tax` section of `ledger.json`: realized
   short-term gain, realized long-term gain, dividends and number of sales.
6. Open questions: read `research/open-questions.md` and follow the instructions at its
   top. For each question whose month has arrived, write up the evidence and a
   recommendation. The owner decides; never change a rule because of that file.
7. Deliver by pull request only. Create a branch `research/YYYY-MM`, commit the changed
   `targets/*.json` files plus `research/YYYY-MM.md`, and open a pull request titled
   "Research run YYYY-MM". Never push to `main`. Merging is the owner's approval, and
   the next scheduled bot run trades whatever `main` holds.
8. The pull request description and `research/YYYY-MM.md` hold the summary: what
   changed for each strategy, one line of reasoning per change, the review from step 5,
   the open questions from step 6, anything that failed, and the data gaps.
9. A proposed change to the rules (this playbook, the universe lists, the settings in
   `portfolio_bot.py`) goes in the same pull request as its own commit, with the reason
   and the evidence. Propose at most one rule change per run.
10. If a step fails or the data looks wrong, leave the old file in place and say why.
    Never guess a number.

## Buy and sell list (every run, after the targets are written)

Since January 2027 the owner places the orders by hand. Each run gives them a list.

1. On the run's branch, with the new targets files in place, install both requirement
   files (`pip install -r requirements.txt -r requirements-research.txt`) and run
   `python buy_list.py --deposit 325 --record`. Use another amount only if the owner
   gave one for this month.
2. Copy the printed buy list and sell list, unchanged, into `research/YYYY-MM.md`, the
   pull request description and the final reply to the owner.
3. Commit `research/buy-log.csv`. It is the record the next month's sell list is
   built from, and it assumes the owner bought and sold what the list said.
4. If the owner says they skipped or changed orders, correct `research/buy-log.csv`
   to match before running the script.
5. If the script fails, say so and give no list. Never write a buy or sell list by
   hand, and never tell the owner what to buy beyond what the script prints.

## Turnover (grok_style, claude_style, ww3, inverse_cramer)

`pelosi_autopilot` is a copy of a published list, so the rules below about scores do not
apply to it. The bot's `tax_aware` selling still does.

A gain on shares held a year or less is taxed as ordinary income. The bot therefore
treats a holding that leaves the targets this way (`SELL_POLICY` in `portfolio_bot.py`):
it is sold at once if that realizes a loss, and if it is in profit it is kept until
the shares are more than a year old. A holding that stays a target is never trimmed.

So the targets decide what gets sold, and when. Keep turnover low:

- Read the sleeve's current `targets/<name>.json` first.
- A current holding stays while it is still among the 30 best scores (ww3: the 20
  best; inverse_cramer: still on the 90-day bearish list). It leaves only if it falls
  out of that group.
- New names fill only the slots that opened.
- Do not drop a name and add it back within 30 days. A loss taken that way cannot be
  used (wash sale rule).
- `sell_now` forces an immediate sale of a short-term winner. Use it only when
  (a) a claude_style holding's `wrong_if` condition has come true, or (b) the company
  is being acquired, delisted or is in bankruptcy. Give the reason in the summary.
- Report the turnover in the summary: names dropped, names added, names in `sell_now`.

These are our rules. The Grok white paper re-picks all 15 every month and ignores taxes.

### Checking whether the wait is worth it

`ledger.json` records, per sleeve, each holding that was dropped but is still held:
`"dropped": {"XYZ": ["date dropped", price then]}`. Every run:

- For each such holding, report its price change since it was dropped next to the
  change in its sleeve's NAV over the same dates (from `performance/history.csv`).
- Append the figures to `research/dropped-holdings.md`.
- In the same file, keep a list of every holding the bot sold at a loss: date, sale
  price, price now, and the sleeve's NAV change over the same dates. A sold loser is a
  name that left the targets and is in neither `positions` nor `dropped`. This tests
  the other half of the rule (open question 2).
- Once six months of figures exist, say plainly whether the waiting holdings have
  lagged their sleeves by more than the tax a sale would have cost, and only then
  propose a change to `SELL_POLICY`.

## grok_style (monthly)

1. `python research_data.py table sp500` and read `data_pack/sp500_table.csv`.
2. First pass: give every company a 1–100 score from its row and the macro note.
   Score how attractive the stock is to hold for the next month.
3. `python research_data.py detail <the 60 highest-scored symbols>` and read
   `data_pack/detail.json`.
4. Second pass: for each of the 60, write a short report in four parts (recent news,
   financials, valuation, economic outlook) and a final 1–100 score. Use only the
   data pack and the macro note.
5. Take the 30 best reports. Build a portfolio of exactly 15 assets to hold for one
   month, with the aim of beating the S&P 500. Allowed: those stocks and US-listed
   ETFs (broad market, sector, bond, TIPS). Not allowed: leveraged, inverse or
   volatility products. Choose the weights freely; the paper sets no cap.

## claude_style (monthly)

Uses the same table, shortlist and reports as grok_style when both run together.

1. Builder: from the 30 best reports, pick exactly 15 stocks or ETFs. No weight above
   20%. Each holding needs a thesis and a `wrong_if` condition that can be checked
   against data at the next run. Short-term Treasury ETFs are allowed for money the
   builder does not want in stocks.
2. Auditor: as a separate step, check the draft against those rules and against the
   reports. Reject any holding whose thesis the data pack does not support. One
   revision is allowed. If the second draft fails, keep last month's file.
3. Review last month's `wrong_if` conditions. A holding whose condition came true is
   removed and listed in `sell_now`.

## ww3 (monthly)

1. `python research_data.py table ww3`, then
   `python research_data.py detail <all symbols in that table>`.
2. Score each company 1–100 as the sum of four parts:
   - 0–30: share of revenue from defense, space, cyber or government customers: 30 times
     the `defenseShare` column of the ww3 table, rounded. The figures are fixed numbers from
     annual reports, kept in `research_data.py`. Where the column is empty the report gives
     no figure: score that part from general knowledge and name the company under data gaps
   - 0–30: contract wins, backlog and guidance in the headlines
   - 0–20: financial strength (margins, cash flow, debt)
   - 0–20: valuation against growth
3. Hold the 15 highest scores. Weight in proportion to score, then cap any weight at
   12% and spread the excess over the rest.

## pelosi_autopilot (monthly)

This file is half of the `pelosi` sleeve. It copies what Autopilot publishes. It involves
no scoring and no judgment.

1. Read https://start.joinautopilot.com/strategies/pelosi-tracker-8735. Note the
   holdings date, every holding it names with a weight, and the count and combined
   weight of the holdings it does not name.
2. Find the newest full list of Pelosi Tracker+ holdings on Autopilot's own public
   pages. https://start.joinautopilot.com/journal/how-to-track-congress-stock-trades
   carries a dated list; search Autopilot's site for a newer one.
3. Write `targets/pelosi_autopilot.json`. Holdings named with a weight get that weight.
   The other names in the full list share the unnamed remainder equally. In `thesis`
   put the source and its date.
4. Checks: the number of names must equal the holdings count on the page, and every
   holding the page names must be in the full list. If a check fails, or the full list
   is more than 120 days older than the page, keep the old file and say why. Never add
   a name from memory or from a site other than Autopilot's.

## inverse_cramer (every three months)

1. Read Quiver Quantitative's public Jim Cramer tracker page and list his mentions
   from the last 90 days tagged Bearish, Sell or Trim, with dates.
2. Count mentions per ticker. `python research_data.py caps <those tickers>`.
3. Keep the 20 largest by market cap. Weight them equally (the owner's choice; Autopilot
   weights by mention count).
4. If the page cannot be read completely and reliably, keep the old file and say so.
