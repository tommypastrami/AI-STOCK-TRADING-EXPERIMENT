# AI stock trading experiment

A small real-money test of six stock-picking methods running side by side in one
Alpaca brokerage account. Four of them use Claude to pick stocks from published or
home-made rules. One copies Nancy Pelosi's disclosed trades. One is a plain basket
of index funds for comparison.

This is an experiment, not investment advice. The strategies are untested, the code
is a hobby project, and the money in it can be lost.

## Performance

<!-- PERFORMANCE:START -->
_No runs yet._
<!-- PERFORMANCE:END -->

The bot rewrites this section after every run. The raw numbers are in
`performance/history.csv`.

## The six sleeves

Every deposit is split in the ratio 60 : 60 : 60 : 60 : 60 : 25, whatever its size.
The planned buy-in is **$325 a month**.

| Sleeve | Per $325 | What it holds | Where the picks come from |
|---|---:|---|---|
| `pelosi` | $60 | Top 10 stocks by net disclosed purchases over 3 years | House Clerk filings, read by the bot |
| `grok_style` | $60 | 15 stocks or ETFs | Monthly Claude run following the method in Lopez-Lira's Grok white paper |
| `claude_style` | $60 | 15 stocks or ETFs, 20% cap each | Monthly Claude run: research, builder, auditor |
| `ww3` | $60 | 15 defense, aerospace and cyber stocks | Monthly Claude run scoring a fixed list |
| `diversification` | $60 | VOO, IVV, BRK.B, QQQ, SCHG, VUG, IBIT, equal weight | Fixed list in `portfolio_bot.py` |
| `inverse_cramer` | $25 | 20 stocks Jim Cramer was bearish on, equal weight | Claude run reading Quiver's public tracker, every 3 months |

Each sleeve keeps its own cash and shares in `ledger.json`. Gains and losses stay in
the sleeve that made them, and dividends are reinvested in the sleeve that earned
them. Each sleeve has a NAV that starts at 100 and moves only with its investments,
never with deposits, so sleeves can be compared fairly.

## How it runs

1. **Every Tuesday**, GitHub Actions runs `portfolio_bot.py`. It reads new deposits
   and dividends from Alpaca, splits them, trades each sleeve toward its targets,
   and updates the ledger and the table above.
2. **Every month**, a scheduled Claude session does the research in `PLAYBOOK.md`
   and opens a pull request with new `targets/*.json` files and its reasoning.
3. **A person merges the pull request.** That is the approval step. Nothing Claude
   proposes is traded until it is on `main`.

Claude never places orders and never sees the Alpaca keys.

## Set up (once)

1. **Open an Alpaca account** at alpaca.markets and generate *paper trading* API keys.
2. **Add the keys to this repo, in a protected environment.** Settings → Environments →
   New environment → name it `trading`. Under *Deployment branches and tags* choose
   *Selected branches and tags* and add `main`. Then, in that environment, add two
   *environment secrets*: `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`. Do not add them as
   repository secrets.
3. **Enable Actions** on the Actions tab if GitHub asks. In Settings → Actions → General,
   set *Fork pull request workflows* to require approval for all outside collaborators.
4. **Paper trial.** Actions → Portfolio run → Run workflow. Tick *execute* and set
   *deposit* to `325`. Read the log, then check the Performance table. Repeat with a
   different deposit to see the split.
5. **Get first targets.** Run the research in `PLAYBOOK.md` once and merge its pull
   request. Until then the four research sleeves hold cash.
6. **Go live** when the paper trial looks right:
   - Fund the live Alpaca account and generate *live* API keys.
   - Replace the two environment secrets with the live keys.
   - Settings → Secrets and variables → Actions → Variables → add `TRADING_MODE` with
     the value `live`.
   - Delete `ledger.json` and `performance/history.csv` so the real record starts clean.
7. **Fund it.** Set up a recurring $325 transfer in Alpaca, or deposit by hand. Any
   amount at any time works; the next run splits it by the same ratio.

## Maintain

- **Monthly:** read the research pull request and merge it. Merge only pull requests
  you recognise. This repo is public, and anyone can open one.
- **Deposits:** no action needed. The bot finds them on its next run.
- **Change the split:** edit `SHARES` in `portfolio_bot.py`.
- **Change the index basket:** edit `DIVERSIFICATION_TICKERS` in `portfolio_bot.py`.
- **Change the defense list:** edit `WW3_UNIVERSE` in `research_data.py`.
- **A run failed:** open it on the Actions tab. The log says what happened. A run on a
  market holiday does nothing and is not a failure.
- **Do not trade by hand** in the Alpaca account and do not edit `ledger.json`. The
  bot expects the account to hold only what the ledger says.
- **Pause:** Actions → Portfolio run → ⋯ → Disable workflow.
- **Keys:** never commit them. If one leaks, regenerate it in Alpaca and update the secret.
- **Taxes:** in a taxable account every sale is a taxable event. See *Selling and
  taxes* below. Alpaca issues the tax forms.
- **Small orders:** Alpaca rejects buys under $1. A position too small to buy waits
  in cash until the sleeve grows.

## Selling and taxes

The bot is built to sell rarely, because a gain on shares held a year or less is
taxed as ordinary income.

- A holding is sold only when it leaves its sleeve's targets, and then in full.
- A holding that stays is never trimmed. Deposits, dividends and sale proceeds go to
  whatever is furthest below its target, so new money does the rebalancing.
- The research rules in `PLAYBOOK.md` keep an existing holding unless it has clearly
  fallen out of favour, and each run reports how many names it replaced.
- `diversification` never sells unless its list is edited.

What this costs: a sleeve can drift away from its target weights, and the research
sleeves follow their source methods less closely than a full monthly re-pick would.

## Security

The repo is public. The Alpaca keys are not in it and must never be.

What protects the account:

- The keys live in the `trading` environment, which only runs on `main`. A workflow
  started from any other branch cannot read them.
- The only workflow that uses the keys starts on a schedule or by hand. Pull requests
  never trigger it, so a stranger's pull request cannot reach the keys.
- The actions the workflow uses are pinned to exact commits, and the Python packages
  are pinned by hash in `requirements.txt`, so a tampered release is not picked up.
- The bot refuses stocks under $5 and anything traded over the counter, and a targets
  file must pass format checks. A bad file can misdirect one sleeve's money at most.
- Alpaca's trading keys can place and cancel orders. They cannot withdraw money or
  link a bank; that takes the dashboard login and its two-factor code.

What still depends on the owner:

- **Merging.** Anything merged into `main` runs with the keys on the next schedule.
  The *Pull request check* goes red when a request touches code or settings. Read
  those line by line. A request that only changes `targets/` and `research/` goes green.
- **The research run has write access to this repo.** It is told to open pull requests
  and never to merge. Treat a pull request you did not expect as suspect.
- **Logins.** Keep two-factor authentication on for both GitHub and Alpaca.
- **Scope.** Keep only this experiment's money in the Alpaca account, leave options
  and crypto switched off there, and regenerate the keys if anything looks wrong.
- **Privacy.** Holdings, dollar amounts and run logs here are visible to everyone.

To update a pinned package: edit `requirements.in`, run
`pip-compile --generate-hashes --strip-extras -o requirements.txt requirements.in`,
and commit both files.

## What is copied and what is ours

| Sleeve | From a published method | Our own choices |
|---|---|---|
| `pelosi` | Public filings under the STOCK Act | The weighting rule. Autopilot does not publish its own. |
| `grok_style` | Score S&P 500 companies 1–100, keep 30, model picks 15 and their weights, monthly | Claude does the scoring, in two passes, from Yahoo data; holdings are kept while they stay in the top 30 |
| `claude_style` | Public descriptions: about 15 holdings, research, builder, auditor | Every number and prompt |
| `ww3` | The theme | The list, the rubric, the weights, the schedule |
| `inverse_cramer` | Autopilot's rules: bearish mentions, top 20 by market cap, quarterly | Equal weights, 90-day lookback |

None of these will match the Autopilot portfolios they imitate.

## Files

| File | Purpose |
|---|---|
| `portfolio_bot.py` | The bot: ledger, deposits, dividends, orders, this README's table |
| `PLAYBOOK.md` | Instructions for the monthly Claude research run |
| `research_data.py` | Free data pulls for the research run (Wikipedia, Yahoo) |
| `targets/` | Current picks for the four research sleeves |
| `research/` | One write-up per research run |
| `ledger.json` | Who owns what. Written by the bot. |
| `performance/history.csv` | One row per sleeve per run |
| `.github/workflows/portfolio-run.yml` | The weekly schedule |
| `.github/workflows/pr-check.yml` | Flags pull requests that change code or settings |
| `requirements.in`, `requirements.txt` | The bot's packages and their hash-pinned lock |
