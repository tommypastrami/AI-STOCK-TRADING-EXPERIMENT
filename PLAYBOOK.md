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
     "holdings": [
       {"symbol": "NVDA", "weight": 0.08, "score": 84,
        "thesis": "one or two sentences", "wrong_if": "a specific, checkable condition"}
     ]
   }
   ```

   Weights sum to 1. Symbols are US-listed tickers in Alpaca's format (`BRK.B`).
5. Review: read `performance/history.csv` and report each sleeve's NAV change since the
   last research run. Check last month's `wrong_if` conditions against the new data.
6. Deliver by pull request only. Create a branch `research/YYYY-MM`, commit the changed
   `targets/*.json` files plus `research/YYYY-MM.md`, and open a pull request titled
   "Research run YYYY-MM". Never push to `main`. Merging is the owner's approval, and
   the next scheduled bot run trades whatever `main` holds.
7. The pull request description and `research/YYYY-MM.md` hold the summary: what
   changed for each strategy, one line of reasoning per change, the review from step 5,
   anything that failed, and the data gaps.
8. A proposed change to the rules (this playbook, the universe lists, the settings in
   `portfolio_bot.py`) goes in the same pull request as its own commit, with the reason
   and the evidence. Propose at most one rule change per run.
9. If a step fails or the data looks wrong, leave the old file in place and say why.
   Never guess a number.

## Turnover (grok_style, claude_style, ww3)

A sale of a winner is taxed, and a gain on shares held a year or less is taxed as
ordinary income. The bot sells a holding only when it leaves the targets, so the
targets decide the turnover. Keep it low:

- Read the sleeve's current `targets/<name>.json` first.
- A current holding stays while it is still among the 30 best scores (ww3: the 20
  best). It leaves only if it falls out of that group or its `wrong_if` came true.
- New names fill only the slots that opened.
- Target weights are still yours to set, but the bot never trims a holding that
  stays. It steers new money toward whatever is furthest below target.
- Report the turnover in the summary: names dropped, names added.

This is our rule. The Grok white paper re-picks all 15 every month.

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
   removed.

## ww3 (monthly)

1. `python research_data.py table ww3`, then
   `python research_data.py detail <all symbols in that table>`.
2. Score each company 1–100 as the sum of four parts:
   - 0–30: share of revenue from defense, space, cyber or government customers
   - 0–30: contract wins, backlog and guidance in the headlines
   - 0–20: financial strength (margins, cash flow, debt)
   - 0–20: valuation against growth
3. Hold the 15 highest scores. Weight in proportion to score, then cap any weight at
   12% and spread the excess over the rest.

## inverse_cramer (every three months)

1. Read Quiver Quantitative's public Jim Cramer tracker page and list his mentions
   from the last 90 days tagged Bearish, Sell or Trim, with dates.
2. Count mentions per ticker. `python research_data.py caps <those tickers>`.
3. Keep the 20 largest by market cap. Weight them equally (the owner's choice; Autopilot
   weights by mention count).
4. If the page cannot be read completely and reliably, keep the old file and say so.
