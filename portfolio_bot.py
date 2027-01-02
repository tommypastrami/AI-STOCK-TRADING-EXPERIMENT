#!/usr/bin/env python3
"""
portfolio_bot.py  --  six strategy "sleeves" in one Alpaca account.

    python portfolio_bot.py                 # dry run: prints the plan, changes nothing
    python portfolio_bot.py --execute       # trades on Alpaca PAPER and saves the ledger
    python portfolio_bot.py --execute --deposit 325   # paper only: pretend $325 arrived

Real money needs --live AND the environment variable ALPACA_LIVE_CONFIRM=yes.
Keys come from the environment: ALPACA_API_KEY, ALPACA_SECRET_KEY.

How the money is kept apart
  * Every deposit is split by SHARES (60:60:60:60:60:25), whatever its size.
  * Each sleeve owns its own cash and share quantities in ledger.json. Gains stay
    in the sleeve that made them. Nothing is moved between sleeves.
  * Dividends go to the sleeves that hold the paying stock and are reinvested.
  * A sleeve's NAV starts at 100 and moves only with its investments, never with
    deposits, so NAV change is the sleeve's performance.
  * Sales are kept to a minimum. A holding is sold only after it leaves its sleeve's
    targets, and under the default "tax_aware" policy a winner then waits until the
    shares are more than a year old. See SELL_POLICY. New money, not selling, pulls
    a sleeve back toward its target weights.

Where the targets come from
  pelosi           Half from House Clerk filings of the members in PELOSI_MEMBERS.
                   OUR rule: purchases minus sales over 3 years (range midpoints),
                   pooled, top 10, options counted as the underlying stock.
                   Half from targets/pelosi_autopilot.json, the holdings Autopilot
                   publishes for its Pelosi Tracker+ (see PELOSI_AUTOPILOT_SHARE).
  diversification  Equal weight in DIVERSIFICATION_TICKERS.
  the other four   targets/<name>.json, written by the monthly Claude research run
                   that follows PLAYBOOK.md and merged by the owner.

Checked on 2026-12-20: sleeve accounting against a simulated broker (deposits of
different sizes, dividends, price moves, target changes, rejected orders) and the
House Clerk parser on live filings. NOT yet run against Alpaca itself.

Assumptions: the Alpaca account is used for nothing else; stocks and ETFs only.
"""
import argparse
import copy
import csv
import datetime as dt
import io
import json
import math
import os
import re
import sys
import time
import zipfile
from pathlib import Path

# ------------------------------------------------------------------ settings

# Ratio for splitting every deposit. On $325 this is $60 each and $25 for Cramer.
SHARES = {
    "pelosi": 60,
    "grok_style": 60,
    "claude_style": 60,
    "ww3": 60,
    "diversification": 60,
    "inverse_cramer": 25,
}

# Equal weight. VOO and IVV track the same index. IBIT is a spot bitcoin ETF, so
# bitcoin needs no separate crypto account or order type.
DIVERSIFICATION_TICKERS = ["VOO", "IVV", "BRK.B", "QQQ", "SCHG", "VUG", "IBIT"]

# Sleeves read from targets/<name>.json, and the age (days) at which to warn.
FILE_STRATEGIES = {"grok_style": 45, "claude_style": 45, "ww3": 45, "inverse_cramer": 120}

# What happens to a holding once it has left its sleeve's targets.
#   "never"      keep it. The bot only stops buying it; the owner sells by hand.
#   "tax_aware"  sell at once if that realizes a loss. If it is in profit, wait until
#                the shares have been held more than a year, so the gain is long-term.
#   "always"     sell at once.
# A targets file can also list symbols under "sell_now" to override "tax_aware".
SELL_POLICY = {
    "pelosi": "tax_aware",
    "grok_style": "tax_aware",
    "claude_style": "tax_aware",
    "ww3": "tax_aware",
    "diversification": "never",
    "inverse_cramer": "tax_aware",
}

# A withdrawal is taken from every sleeve by SHARES. Name one sleeve here to take
# withdrawals from that sleeve alone (for example after selling its holdings by hand).
WITHDRAW_FROM = None

MIN_TRADE_USD = 1.00       # Alpaca rejects buy orders under $1
MIN_SELL_USD = 0.25        # sells have no minimum at Alpaca; this only avoids dust orders
MIN_PRICE_USD = 5.00       # the bot refuses to buy stocks under $5 or traded over the counter

PELOSI_LOOKBACK_YEARS = 3
PELOSI_TOP_N = 10
# House members whose trade filings feed the pelosi sleeve, as (last name, first name)
# in the Clerk's index. Their trades are pooled by dollar amount. Ro Khanna is left
# out: his filings are paper scans with no text to read.
PELOSI_MEMBERS = [("Pelosi", "Nancy"), ("Cisneros", "Gilbert"),
                  ("Wasserman Schultz", "Debbie"), ("Crenshaw", "Daniel")]
# Share of the pelosi sleeve that follows targets/pelosi_autopilot.json: the names and
# weights Autopilot publishes for its Pelosi Tracker+, copied by the monthly research
# run. The rest follows the filings above. Without that file the filings get it all.
PELOSI_AUTOPILOT_SHARE = 0.5
PELOSI_AUTOPILOT_MAX_AGE = 45      # days before the bot warns that the file is old

HERE = Path(__file__).resolve().parent
TARGETS_DIR = HERE / "targets"
STATE_DIR = HERE / "state"
LEDGER_PATH = HERE / "ledger.json"
HISTORY_PATH = HERE / "performance" / "history.csv"
README_PATH = HERE / "README.md"
USER_AGENT = "portfolio-bot/0.3 (personal research script)"
SYMBOL = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")


def today():
    return dt.date.today()


def normalize(weights):
    """Drop non-positive entries and scale the rest to sum to 1."""
    w = {s.upper(): float(v) for s, v in weights.items() if float(v) > 0}
    total = sum(w.values())
    return {s: v / total for s, v in w.items()} if total > 0 else {}


# ------------------------------------------------------------------ targets

def load_targets_file(name):
    """Read and check targets/<name>.json: {"computed_on": "YYYY-MM-DD", "weights": {...}}."""
    path = TARGETS_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"targets/{name}.json not found")
    data = json.loads(path.read_text())
    weights = data["weights"]
    bad = [s for s in weights if not SYMBOL.match(str(s).upper())]
    if bad:
        raise ValueError(f"bad symbols in targets/{name}.json: {bad}")
    if not 1 <= len(weights) <= 40:
        raise ValueError(f"targets/{name}.json has {len(weights)} holdings")
    if abs(sum(float(v) for v in weights.values()) - 1) > 0.02:
        raise ValueError(f"weights in targets/{name}.json do not sum to 1")
    age = (today() - dt.date.fromisoformat(data["computed_on"])).days
    limit = PELOSI_AUTOPILOT_MAX_AGE if name == "pelosi_autopilot" else FILE_STRATEGIES[name]
    if age > limit:
        print(f"    WARNING: targets/{name}.json is {age} days old")
    urgent = {str(x).upper() for x in data.get("sell_now", [])}
    return normalize(weights), data["computed_on"], urgent


CLERK = "https://disclosures-clerk.house.gov/public_disc"
PTR_ROW = re.compile(r"(?<![A-Za-z])(?P<type>P|S|E)(?:\s*\(partial\))?\s+"
                     r"(?P<traded>\d{2}/\d{2}/\d{4})\s+(?P<notified>\d{2}/\d{2}/\d{4})\s+\$")
PTR_TICKER = re.compile(r"\(([A-Z][A-Z.]{0,5})\)")
PTR_KIND = re.compile(r"\[([A-Z]{2})\]")
PTR_AMOUNT = re.compile(r"\$([\d,]+)")
PTR_LABEL_LINE = re.compile(r"^[A-Za-z ]{1,30}:\s")          # "F  S  : New", "D  : Sold ..."
PTR_PAGE_HEADER = re.compile(r"^(ID Owner Asset|Type Date Gains|\$200\?)")


def parse_ptr_text(text):
    """Pull trades out of the text of one Periodic Transaction Report.

    A trade starts on the line holding 'TYPE mm/dd/yyyy mm/dd/yyyy $low -' and runs
    until the next label line (filing status, description). The ticker, the asset
    type code and the top of the amount range can sit on either line:
        Alphabet Inc. - Class A (GOOGL) [ST] S (partial) 12/21/2022 12/21/2022 $500,001 -
        $1,000,000
        Amazon.com, Inc. - Common Stock P 12/30/2025 12/30/2025 $100,001 -
        (AMZN) [OP] $250,000
        Apple Inc. - Common Stock (AAPL) S (partial) 12/24/2025 12/24/2025 $5,000,001 -
        [ST] $25,000,000
    Rows with no ticker (real estate, private funds) are skipped.
    """
    lines = [ln for ln in text.splitlines() if not PTR_PAGE_HEADER.match(ln.strip())]
    trades = []
    for i, line in enumerate(lines):
        m = PTR_ROW.search(line)
        if not m:
            continue
        block = [line]
        for nxt in lines[i + 1:i + 4]:
            if PTR_LABEL_LINE.match(nxt.strip()) or PTR_ROW.search(nxt):
                break
            block.append(nxt)
        row = " ".join(block)
        tickers = PTR_TICKER.findall(row)
        if not tickers:
            continue
        kind = PTR_KIND.search(row)
        amounts = [int(a.replace(",", "")) for a in PTR_AMOUNT.findall(row[row.index(m.group(0)):])]
        low = amounts[0]
        high = amounts[1] if len(amounts) > 1 and amounts[1] > low else low
        month, day, year = m.group("traded").split("/")
        trades.append({
            "ticker": tickers[-1], "kind": kind.group(1) if kind else "",
            "type": m.group("type"), "date": f"{year}-{month}-{day}",
            "amount": (low + high) / 2,
        })
    return trades


def pelosi_weights(trades, as_of=None):
    """Ours: purchases minus sales (range midpoints) over the lookback, top 10 by net."""
    cutoff = (as_of or today()) - dt.timedelta(days=365 * PELOSI_LOOKBACK_YEARS)
    net, seen = {}, set()
    for t in trades:
        key = (t["ticker"], t["type"], t["date"], t["amount"], t["kind"])
        if key in seen or dt.date.fromisoformat(t["date"]) < cutoff:
            continue                        # amended filings repeat the same rows
        seen.add(key)
        sign = {"P": 1, "S": -1}.get(t["type"], 0)
        net[t["ticker"]] = net.get(t["ticker"], 0) + sign * t["amount"]
    top = sorted((v, k) for k, v in net.items() if v > 0)[-PELOSI_TOP_N:]
    return normalize({k: v for v, k in top})


def blend(first, second, second_share):
    """Mix two sets of weights. A symbol in both gets both parts."""
    out = {}
    for weights, share in ((first, 1 - second_share), (second, second_share)):
        for symbol, w in weights.items():
            out[symbol] = out.get(symbol, 0) + w * share
    return normalize(out)


def pelosi_trades():
    import pdfplumber
    import requests
    import xml.etree.ElementTree as ET
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    cache = STATE_DIR / "ptr"
    cache.mkdir(parents=True, exist_ok=True)
    trades = []
    for year in range(today().year - PELOSI_LOOKBACK_YEARS, today().year + 1):
        resp = session.get(f"{CLERK}/financial-pdfs/{year}FD.ZIP", timeout=60)
        if resp.status_code == 404 and year == today().year:
            continue                        # the Clerk has not posted this year's index yet
        resp.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            root = ET.fromstring(zf.read(f"{year}FD.xml"))
        for member in root.iter("Member"):
            last = (member.findtext("Last") or "").strip().lower()
            first = (member.findtext("First") or "").strip().lower()
            if not any(last == l.lower() and first.startswith(f.lower()) for l, f in PELOSI_MEMBERS):
                continue
            if (member.findtext("FilingType") or "").strip() != "P":
                continue
            doc_id = (member.findtext("DocID") or "").strip()
            parsed = cache / f"{doc_id}.json"
            if not parsed.exists():
                pdf = session.get(f"{CLERK}/ptr-pdfs/{year}/{doc_id}.pdf", timeout=60)
                if pdf.status_code != 200:
                    continue                # not posted yet; retried on the next run
                with pdfplumber.open(io.BytesIO(pdf.content)) as doc:
                    text = "\n".join(page.extract_text() or "" for page in doc.pages)
                if not text.strip():
                    print(f"    pelosi: filing {doc_id} is a scan with no text; read it by hand")
                parsed.write_text(json.dumps(parse_ptr_text(text)))
            trades.extend(json.loads(parsed.read_text()))
    return trades


def gather_targets():
    """Returns ({sleeve: weights}, {sleeve: symbols to sell at once}).

    A sleeve with no targets keeps what it has.
    """
    targets, urgent = {}, {}
    for name in SHARES:
        try:
            if name == "pelosi":
                weights, note = pelosi_weights(pelosi_trades()), "from House Clerk filings"
                try:
                    published, computed_on, _ = load_targets_file("pelosi_autopilot")
                    weights = blend(weights, published, PELOSI_AUTOPILOT_SHARE)
                    note += (f", {PELOSI_AUTOPILOT_SHARE:.0%} from Autopilot's published "
                             f"list of {computed_on}")
                except FileNotFoundError:
                    note += " only (no targets/pelosi_autopilot.json)"
                except Exception as err:
                    note += f" only (targets/pelosi_autopilot.json ignored: {err})"
            elif name == "diversification":
                weights = {t: 1 / len(DIVERSIFICATION_TICKERS) for t in DIVERSIFICATION_TICKERS}
                note = "equal weight"
            else:
                weights, computed_on, urgent[name] = load_targets_file(name)
                note = f"research run of {computed_on}"
            if not weights:
                raise RuntimeError("no holdings produced")
            targets[name] = weights
            print(f"[{name}] {len(weights)} holdings, {note}")
        except Exception as err:
            print(f"[{name}] no targets ({type(err).__name__}: {err}); the sleeve is left as it is")
    return targets, urgent


# ------------------------------------------------------------------ ledger

def new_ledger():
    blank = {"units": 0.0, "contributed": 0.0, "cash": 0.0, "positions": {}, "dropped": {}}
    return {"sleeves": {name: copy.deepcopy(blank) for name in SHARES}, "lots": {}, "tax": {},
            "cursors": {}, "total_units": 0.0, "total_contributed": 0.0}


def load_ledger():
    ledger = json.loads(LEDGER_PATH.read_text()) if LEDGER_PATH.exists() else new_ledger()
    for name in SHARES:                     # a sleeve added to SHARES later starts empty
        ledger["sleeves"].setdefault(name, copy.deepcopy(new_ledger()["sleeves"][name]))
        ledger["sleeves"][name].setdefault("dropped", {})
    ledger.setdefault("lots", {})
    ledger.setdefault("tax", {})
    return ledger


def sleeve_value(sleeve, prices):
    return sleeve["cash"] + sum(q * prices[s] for s, q in sleeve["positions"].items())


def nav(sleeve, prices):
    return sleeve_value(sleeve, prices) / sleeve["units"] if sleeve["units"] > 1e-9 else 100.0


def contribute(ledger, amount, prices):
    """Split a deposit (or a withdrawal, if negative) across sleeves by SHARES."""
    total_value = sum(sleeve_value(s, prices) for s in ledger["sleeves"].values())
    total_nav = total_value / ledger["total_units"] if ledger["total_units"] > 1e-9 else 100.0
    ledger["total_units"] += amount / total_nav
    ledger["total_contributed"] += amount
    shares = {WITHDRAW_FROM: 1} if (amount < 0 and WITHDRAW_FROM in SHARES) else SHARES
    for name, share in shares.items():
        sleeve, part = ledger["sleeves"][name], amount * share / sum(shares.values())
        sleeve["units"] += part / nav(sleeve, prices)       # units bought at today's NAV
        sleeve["cash"] += part
        sleeve["contributed"] += part


def spread_cash(ledger, amount, prices, symbol=None):
    """Credit cash to sleeves: by holdings of `symbol` if given, else by sleeve value."""
    sleeves = ledger["sleeves"]
    basis = {n: s["positions"].get(symbol, 0) for n, s in sleeves.items()} if symbol else {}
    if sum(basis.values()) <= 0:
        basis = {n: max(sleeve_value(s, prices), 0) for n, s in sleeves.items()}
    if sum(basis.values()) <= 0:
        basis = dict(SHARES)
    for name, weight in basis.items():
        sleeves[name]["cash"] += amount * weight / sum(basis.values())


def lot_add(ledger, symbol, qty, price):
    if qty > 0:
        ledger["lots"].setdefault(symbol, []).append([str(today()), qty, price])


def tax_year(ledger):
    """This calendar year's running totals for the tax return."""
    return ledger.setdefault("tax", {}).setdefault(
        str(today().year), {"short_term": 0.0, "long_term": 0.0, "dividends": 0.0, "sales": 0})


def lot_remove(ledger, symbol, qty, sold_at=None):
    """Take shares out oldest first, the way the broker does (FIFO).

    With `sold_at` (the price of a real sale) the gain or loss on each lot is added to
    the year's tally: long-term if held more than one year, otherwise short-term.
    """
    lots = ledger["lots"].get(symbol, [])
    if sold_at is not None and qty > 1e-12 and lots:
        tax_year(ledger)["sales"] += 1
    while qty > 1e-12 and lots:
        take = min(qty, lots[0][1])
        if sold_at is not None:
            kind = "long_term" if is_long_term(lots[0][0]) else "short_term"
            tax_year(ledger)[kind] += take * (sold_at - lots[0][2])
        lots[0][1] -= take
        qty -= take
        if lots[0][1] <= 1e-12:
            lots.pop(0)
    if not lots:
        ledger["lots"].pop(symbol, None)


def is_long_term(bought_on):
    """True once shares bought on that date have been held more than one year."""
    bought = dt.date.fromisoformat(bought_on)
    try:
        anniversary = bought.replace(year=bought.year + 1)
    except ValueError:                      # bought on 29 February
        anniversary = dt.date(bought.year + 1, 3, 1)
    return today() > anniversary


def tax_free_qty(ledger, symbol, price):
    """Shares that can be sold now without a short-term gain.

    The broker always sells the oldest shares first, so count lots from the oldest
    and stop at the first one that is both in profit and a year old or less.
    """
    total = 0.0
    for bought_on, qty, cost in ledger["lots"].get(symbol, []):
        if price > cost and not is_long_term(bought_on):
            break
        total += qty
    return total


def reconcile_positions(ledger, real_qty, prices, spare_cash=None):
    """Make the ledger add up to what the account really holds.

    Fewer shares than the ledger says, with matching unexplained cash (or on a paper
    account, where cash is not tracked): someone sold by hand, so the sleeves that
    held the shares get the proceeds. Otherwise it is a split or similar, and only
    the share counts change.
    """
    held = {}
    for sleeve in ledger["sleeves"].values():
        for symbol, qty in sleeve["positions"].items():
            held[symbol] = held.get(symbol, 0) + qty
    for symbol in sorted(set(held) | set(real_qty)):
        book, real = held.get(symbol, 0), real_qty.get(symbol, 0)
        by_hand = False
        if abs(book - real) > 1e-6 * max(real, 1e-3):
            if book <= 0:
                print(f"  NOTE: {symbol} is in the account but in no sleeve; the bot leaves it alone")
                continue
            proceeds = max(book - real, 0) * prices.get(symbol, 0)
            by_hand = real < book and (spare_cash is None or spare_cash >= 0.5 * proceeds)
            print(f"  NOTE: ledger had {book:.6f} {symbol}, account has {real:.6f}"
                  + ("; treated as sold by hand" if by_hand else "; share counts adjusted"))
            for sleeve in ledger["sleeves"].values():
                if symbol in sleeve["positions"]:
                    qty = sleeve["positions"][symbol]
                    if by_hand:
                        sleeve["cash"] += (qty - qty * real / book) * prices.get(symbol, 0)
                    sleeve["positions"][symbol] = qty * real / book
                    if sleeve["positions"][symbol] <= 1e-9:
                        del sleeve["positions"][symbol]
            if by_hand and spare_cash is not None:
                spare_cash -= proceeds
        tracked = sum(q for _, q, _ in ledger["lots"].get(symbol, []))
        if book <= 0:
            continue
        if real < tracked - 1e-9:                # a sale by hand is tallied at today's price
            lot_remove(ledger, symbol, tracked - real, prices.get(symbol) if by_hand else None)
        elif real > tracked + 1e-9 and tracked > 0 and real > book * 1.01:   # split: keep the dates
            for lot in ledger["lots"][symbol]:
                lot[1] *= real / tracked
                lot[2] *= tracked / real
        elif real > tracked + 1e-9:                                           # unknown age: count as new
            lot_add(ledger, symbol, real - tracked, prices.get(symbol, 0))


# ------------------------------------------------------------------ what each sleeve wants

def sleeve_deltas(sleeve, weights, prices, policy="tax_aware"):
    """Returns ({symbol: dollars}, forced). Positive dollars buy, negative sell.

    Built to sell as little as possible, because a sale of a winner is a taxable gain:
      * A holding is sold only after it has left the sleeve's targets ("never" policy:
        not even then). Whether that sale waits for the one-year mark is decided at
        trade time, where the account's purchase dates are known.
      * A holding that stays is never trimmed, however far it has run.
      * Cash (deposits, dividends, sale proceeds) goes to the holdings furthest below
        their target weight, so new money does the rebalancing.
      * Negative cash (a withdrawal) is covered by selling every holding in proportion;
        those sales are forced and ignore the one-year wait.
    """
    if not weights:
        return {}, False
    value = sleeve_value(sleeve, prices)
    held = {s: q * prices[s] for s, q in sleeve["positions"].items()}
    dropped = {s: v for s, v in held.items() if weights.get(s, 0) == 0}
    if policy == "never":
        deltas = {}
    elif sleeve["cash"] < -0.01 * max(value, 1) and held:
        deltas = {s: sleeve["cash"] * v / sum(held.values()) for s, v in held.items()}
        return {s: d for s, d in deltas.items() if abs(d) >= 0.01}, True
    else:
        deltas = {s: -v for s, v in dropped.items()}
    investable = value - sum(dropped.values())          # dropped names are not part of the mix
    short = {s: weights[s] * investable - held.get(s, 0) for s in weights}
    short = {s: d for s, d in short.items() if d > 0}
    if sleeve["cash"] >= 0.01 and short:
        scale = min(1.0, sleeve["cash"] / sum(short.values()))
        deltas.update({s: d * scale for s, d in short.items()})
    return {s: d for s, d in deltas.items() if abs(d) >= 0.01}, False


# ------------------------------------------------------------------ trading

def trade_symbol(ledger, symbol, wants, price, broker, waiting=(), buy_scale=1.0):
    """Settle one symbol across sleeves and update the ledger from the actual fill.

    Sleeves that sell and sleeves that buy the same symbol are matched against each
    other at the reference price; only the difference goes to the market. Sleeves
    named in `waiting` are selling a dropped holding under the "tax_aware" policy:
    they may sell to another sleeve (no real sale happens), and to the market only
    as far as the oldest shares are at a loss or more than a year old.
    """
    sleeves = ledger["sleeves"]
    buys = {n: d * buy_scale for n, d in wants.items() if d > 0}
    sells = {n: -d for n, d in wants.items() if d < 0}
    total_buy = sum(buys.values())
    held = sum(s["positions"].get(symbol, 0) for s in sleeves.values())
    patient = sum(d for n, d in sells.items() if n in waiting)
    if patient > 0:
        free = sum(sells.values()) - patient
        room = max(total_buy - free, 0) + tax_free_qty(ledger, symbol, price) * price
        if room < patient:
            sells = {n: (d * room / patient if n in waiting else d) for n, d in sells.items()}
            sells = {n: d for n, d in sells.items() if d >= 0.01}
    total_sell = sum(sells.values())
    cross = min(total_buy, total_sell)
    net = total_buy - total_sell
    got_qty = got_cost = sold_qty = sold_cash = 0.0

    if total_buy == 0 and total_sell > 0 and total_sell >= 0.999 * held * price:
        sold_qty, fill_price = broker.sell(symbol, None)    # every holder is selling out
        sold_cash = sold_qty * fill_price
    elif net >= MIN_TRADE_USD:
        got_qty, fill_price = broker.buy(symbol, math.floor(net * 100) / 100, price)   # never overspend
        got_cost = got_qty * fill_price
    elif net <= -MIN_SELL_USD:
        sold_qty, fill_price = broker.sell(symbol, round(min(-net / price, held), 9))
        sold_cash = sold_qty * fill_price
    lot_add(ledger, symbol, got_qty, got_cost / got_qty if got_qty else 0)
    lot_remove(ledger, symbol, sold_qty, fill_price if sold_qty else None)

    for name, dollars in buys.items():                      # buyers share cross + market buy
        part = dollars / total_buy
        qty = part * (cross / price + got_qty)
        if qty > 0:
            sleeves[name]["positions"][symbol] = sleeves[name]["positions"].get(symbol, 0) + qty
            sleeves[name]["cash"] -= part * (cross + got_cost)
    for name, dollars in sells.items():                     # sellers share cross + market sale
        part = dollars / total_sell
        qty = part * (cross / price + sold_qty)
        if qty > 0:
            left = sleeves[name]["positions"].get(symbol, 0) - qty
            sleeves[name]["positions"][symbol] = left
            if left <= 1e-9:
                del sleeves[name]["positions"][symbol]
            sleeves[name]["cash"] += part * (cross + sold_cash)
    if got_qty:
        return ("buy", got_cost)
    if sold_qty:
        return ("sell", sold_cash)
    return None


def trade_round(ledger, targets, urgent, prices, broker):
    """One pass: every sleeve states its wishes, sells go first, then buys."""
    wants, waiting = {}, {}                                 # symbol -> {sleeve: dollars} / {sleeves}
    for name, sleeve in ledger["sleeves"].items():
        weights = {s: w for s, w in (targets.get(name) or {}).items() if s in prices}
        policy = SELL_POLICY.get(name, "tax_aware")
        if weights:                                         # remember when and at what price a name was dropped
            for symbol in sleeve["positions"]:
                if symbol not in weights:
                    sleeve["dropped"].setdefault(symbol, [str(today()), prices[symbol]])
            for symbol in [s for s in sleeve["dropped"] if s in weights or s not in sleeve["positions"]]:
                del sleeve["dropped"][symbol]
        deltas, forced = sleeve_deltas(sleeve, weights, prices, policy)
        for symbol, dollars in deltas.items():
            wants.setdefault(symbol, {})[name] = dollars
            if (dollars < 0 and policy == "tax_aware" and not forced
                    and symbol not in urgent.get(name, ())):
                waiting.setdefault(symbol, set()).add(name)
    net = {s: sum(w.values()) for s, w in wants.items()}
    done = []
    for symbol in sorted(wants, key=lambda s: net[s]):      # most negative (sells) first
        if net[symbol] > 0:
            break
        result = trade_symbol(ledger, symbol, wants[symbol], prices[symbol], broker,
                              waiting.get(symbol, ()))
        if result:
            done.append((symbol,) + result)
    buy_symbols = [s for s in sorted(wants) if net[s] > 0]
    for name, sleeve in ledger["sleeves"].items():          # a sleeve buys only with cash it really has
        mine = [s for s in buy_symbols if wants[s].get(name, 0) > 0]
        total = sum(wants[s][name] for s in mine)
        if total > max(sleeve["cash"], 0) + 1e-9:
            for s in mine:
                wants[s][name] *= max(sleeve["cash"], 0) / total
    net = {s: sum(wants[s].values()) for s in buy_symbols}
    need = sum(net[s] for s in buy_symbols if net[s] >= MIN_TRADE_USD)
    available = broker.available_cash()
    scale = 1.0
    if need > 0 and need > available + 0.005:
        scale = max(available, 0) * 0.995 / need
        print(f"  Buys (${need:,.2f}) exceed available cash (${available:,.2f}); "
              f"buying {scale:.0%} now and the rest on the next run.")
    for symbol in buy_symbols:
        result = trade_symbol(ledger, symbol, wants[symbol], prices[symbol], broker,
                              waiting.get(symbol, ()), scale)
        if result:
            done.append((symbol,) + result)
    return done


def run_trades(ledger, targets, urgent, prices, broker):
    """Up to three passes, so cash freed by a sale in one pass is spent in the next."""
    done = []
    for _ in range(3):
        trades = trade_round(ledger, targets, urgent, prices, broker)
        done.extend(trades)
        if not trades:
            break
    return done


# ------------------------------------------------------------------ brokers

class AlpacaBroker:
    def __init__(self, live):
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.trading.client import TradingClient
        key, secret = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]
        self.client = TradingClient(key, secret, paper=not live)
        self.data = StockHistoricalDataClient(key, secret)

    def is_open(self):
        return self.client.get_clock().is_open

    def cash(self):
        return float(self.client.get_account().cash)

    def available_cash(self):
        account = self.client.get_account()
        return min(float(account.cash), float(account.buying_power))

    def positions(self):
        return {p.symbol: (float(p.qty), float(p.current_price))
                for p in self.client.get_all_positions()}

    def prices(self, symbols):
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockLatestTradeRequest
        out = {}
        symbols = sorted(symbols)
        for i in range(0, len(symbols), 100):
            try:
                trades = self.data.get_stock_latest_trade(StockLatestTradeRequest(
                    symbol_or_symbols=symbols[i:i + 100], feed=DataFeed.IEX))
                out.update({s: float(t.price) for s, t in trades.items()})
            except Exception as err:
                print(f"  price lookup failed for a batch ({err})")
        return out

    def activities(self, kind, cursor):
        """Account activities of one type (CSD, CSW, DIV) after the cursor id."""
        rows, token = [], cursor
        while True:
            params = {"direction": "asc", "page_size": 100}
            if token:
                params["page_token"] = token
            page = self.client.get(f"/account/activities/{kind}", params)
            rows.extend(page)
            if len(page) < 100:
                return rows
            token = page[-1]["id"]

    def _wait(self, order):
        for _ in range(30):
            order = self.client.get_order_by_id(order.id)
            if str(order.status).split(".")[-1].lower() in ("filled", "canceled", "rejected", "expired"):
                break
            time.sleep(1)
        qty = float(order.filled_qty or 0)
        return qty, float(order.filled_avg_price or 0) if qty else 0.0

    def buy(self, symbol, dollars, price):
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest
        try:
            asset = self.client.get_asset(symbol)
            if not asset.tradable:
                print(f"  {symbol}: not tradable on Alpaca, skipped")
                return 0.0, 0.0
            if "OTC" in str(asset.exchange).upper() or price < MIN_PRICE_USD:
                print(f"  {symbol}: over-the-counter or under ${MIN_PRICE_USD:.0f}; the bot does not buy these")
                return 0.0, 0.0
            request = dict(symbol=symbol, side=OrderSide.BUY, time_in_force=TimeInForce.DAY)
            if asset.fractionable:
                request["notional"] = dollars
            else:
                request["qty"] = math.floor(dollars / price)
                if request["qty"] == 0:
                    print(f"  {symbol}: whole shares only and ${dollars:.2f} buys none, skipped")
                    return 0.0, 0.0
            return self._wait(self.client.submit_order(order_data=MarketOrderRequest(**request)))
        except Exception as err:
            print(f"  {symbol}: buy failed ({err})")
            return 0.0, 0.0

    def sell(self, symbol, qty):
        """Sell qty shares, or the whole position when qty is None."""
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest
        try:
            if qty is None:
                return self._wait(self.client.close_position(symbol))
            return self._wait(self.client.submit_order(order_data=MarketOrderRequest(
                symbol=symbol, qty=qty, side=OrderSide.SELL, time_in_force=TimeInForce.DAY)))
        except Exception as err:
            print(f"  {symbol}: sell failed ({err})")
            return 0.0, 0.0


class DryRun:
    """Wraps a broker: reads are real, orders are pretended at the reference price."""

    def __init__(self, broker, prices, positions, cash):
        self.broker, self.ref, self.pos, self.money = broker, prices, dict(positions), cash

    def available_cash(self):
        return self.money

    def buy(self, symbol, dollars, price):
        self.money -= dollars
        return dollars / price, price

    def sell(self, symbol, qty):
        qty = self.pos.get(symbol, 0) if qty is None else qty
        self.money += qty * self.ref[symbol]
        return qty, self.ref[symbol]


# ------------------------------------------------------------------ reporting

def record_history(ledger, prices):
    HISTORY_PATH.parent.mkdir(exist_ok=True)
    new = not HISTORY_PATH.exists()
    with open(HISTORY_PATH, "a", newline="") as fh:
        writer = csv.writer(fh)
        if new:
            writer.writerow(["date", "sleeve", "contributed", "value", "nav"])
        total = 0.0
        for name, sleeve in ledger["sleeves"].items():
            value = sleeve_value(sleeve, prices)
            total += value
            writer.writerow([today(), name, f"{sleeve['contributed']:.2f}", f"{value:.2f}",
                             f"{nav(sleeve, prices):.4f}"])
        total_nav = total / ledger["total_units"] if ledger["total_units"] > 1e-9 else 100.0
        writer.writerow([today(), "TOTAL", f"{ledger['total_contributed']:.2f}", f"{total:.2f}",
                         f"{total_nav:.4f}"])


def performance_markdown():
    """Build the README performance block from performance/history.csv."""
    if not HISTORY_PATH.exists():
        return "_No runs yet._"
    with open(HISTORY_PATH, newline="") as fh:
        rows = list(csv.DictReader(fh))
    names = list(SHARES) + ["TOTAL"]
    latest, month_end = {}, {}                              # month_end[month][sleeve] = nav
    for row in rows:
        latest[row["sleeve"]] = row
        month_end.setdefault(row["date"][:7], {})[row["sleeve"]] = float(row["nav"])
    as_of = rows[-1]["date"]
    out = [f"Last run: {as_of}. NAV starts at 100 and ignores deposits, so its change is "
           "the sleeve's performance.", "",
           "| Sleeve | Deposited | Value | Gain | NAV | Since start |", "|---|---:|---:|---:|---:|---:|"]
    for name in names:
        row = latest.get(name)
        if not row:
            continue
        put, value, level = float(row["contributed"]), float(row["value"]), float(row["nav"])
        gain = value - put
        out.append(f"| {name} | ${put:,.2f} | ${value:,.2f} | {'+' if gain >= 0 else '-'}${abs(gain):,.2f} | "
                   f"{level:.2f} | {level - 100:+.1f}% |")
    out += ["", "Monthly change in NAV:", "", "| Month | " + " | ".join(names) + " |",
            "|---|" + "---:|" * len(names)]
    previous = {name: 100.0 for name in names}
    for month in sorted(month_end):
        cells = []
        for name in names:
            level = month_end[month].get(name)
            if level is None:
                cells.append("")
            else:
                cells.append(f"{(level / previous[name] - 1) * 100:+.1f}%")
                previous[name] = level
        out.append(f"| {month} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def tax_markdown(ledger):
    """The README's tax tally: realized gains and dividends per calendar year."""
    years = {y: t for y, t in (ledger or {}).get("tax", {}).items()
             if t["sales"] or abs(t["dividends"]) > 0.005}
    if not years:
        return ""
    money = lambda v: f"{'-' if v < -0.005 else ''}${abs(v):,.2f}"
    out = ["", "Realized for taxes (the bot's own count; the broker's tax forms are the official record):", "",
           "| Year | Short-term gain | Long-term gain | Dividends | Sales |", "|---|---:|---:|---:|---:|"]
    for year in sorted(years):
        t = years[year]
        out.append(f"| {year} | {money(t['short_term'])} | {money(t['long_term'])} | "
                   f"{money(t['dividends'])} | {t['sales']} |")
    out += ["", "A negative gain is a loss. Short-term means held one year or less. A sale made by hand "
            "is counted at the price on the day the bot noticed it."]
    return "\n".join(out)


def update_readme(ledger=None):
    start, end = "<!-- PERFORMANCE:START -->", "<!-- PERFORMANCE:END -->"
    if not README_PATH.exists():
        return
    text = README_PATH.read_text()
    if start in text and end in text:
        head, rest = text.split(start, 1)
        README_PATH.write_text(head + start + "\n" + performance_markdown() + tax_markdown(ledger)
                               + "\n" + end + rest.split(end, 1)[1])


# ------------------------------------------------------------------ main

def run(broker, ledger, targets, execute, extra_deposit=0.0, live=True, urgent=None):
    """One full pass. Returns (ledger, prices, trades). The ledger is changed in place.

    On a paper account (live=False) the starting balance is play money, so only
    --deposit counts as money put in and the account's cash is not reconciled.
    """
    real = broker.positions()
    symbols = {s for w in targets.values() for s in w} | set(real)
    symbols |= {s for sl in ledger["sleeves"].values() for s in sl["positions"]}
    prices = {s: p for s, (q, p) in real.items()}
    prices.update(broker.prices(symbols - set(prices)))
    missing = sorted(s for w in targets.values() for s in w if s not in prices)
    if missing:
        print(f"  No price for {', '.join(sorted(set(missing)))}; left out of this run")

    spare = broker.cash() - sum(s["cash"] for s in ledger["sleeves"].values()) if live else None
    reconcile_positions(ledger, {s: q for s, (q, p) in real.items()}, prices, spare)

    deposits = extra_deposit
    for kind in ("CSD", "CSW", "DIV") if live else ("DIV",):
        try:
            rows = broker.activities(kind, ledger["cursors"].get(kind))
        except Exception as err:
            print(f"  Could not read {kind} activities ({err})")
            continue
        for row in rows:
            amount = float(row.get("net_amount") or 0)
            if kind == "DIV":
                spread_cash(ledger, amount, prices, row.get("symbol"))
                tax_year(ledger)["dividends"] += amount
                print(f"  Dividend ${amount:.2f} from {row.get('symbol')}")
            else:
                deposits += amount
            ledger["cursors"][kind] = row["id"]
    if deposits:
        contribute(ledger, deposits, prices)
        print(f"  {'Deposit' if deposits > 0 else 'Withdrawal'} of ${abs(deposits):,.2f} "
              "split across sleeves")

    book_cash = sum(s["cash"] for s in ledger["sleeves"].values())
    if live:
        gap = broker.cash() - book_cash
        equity = broker.cash() + sum(q * p for q, p in real.values())
        if gap > max(5.0, 0.01 * equity):                   # cash nobody explained: a deposit
            contribute(ledger, gap, prices)
            print(f"  ${gap:,.2f} of unexplained cash treated as a deposit")
        elif abs(gap) > 0.005:                              # rounding, fees, interest
            spread_cash(ledger, gap, prices)
        book_cash += gap

    if not execute:
        broker = DryRun(broker, prices, {s: q for s, (q, p) in real.items()}, book_cash)
    trades = run_trades(ledger, targets, urgent or {}, prices, broker)
    return ledger, prices, trades


def report(ledger, prices, trades):
    print(f"\n{len(trades)} orders:")
    for symbol, side, dollars in trades:
        print(f"  {side:4s} {symbol:6s} ${dollars:10,.2f}")
    print(f"\n{'sleeve':16s} {'deposited':>10s} {'value':>10s} {'cash':>8s} {'NAV':>8s}")
    for name, sleeve in ledger["sleeves"].items():
        print(f"{name:16s} {sleeve['contributed']:10,.2f} {sleeve_value(sleeve, prices):10,.2f} "
              f"{sleeve['cash']:8,.2f} {nav(sleeve, prices):8.2f}")


def main():
    ap = argparse.ArgumentParser(description="Six-sleeve portfolio bot.")
    ap.add_argument("--execute", action="store_true", help="trade and save (default: print only)")
    ap.add_argument("--live", action="store_true", help="use the real-money account")
    ap.add_argument("--deposit", type=float, default=0.0,
                    help="paper testing only: treat this many dollars as a new deposit")
    args = ap.parse_args()

    if not os.getenv("ALPACA_API_KEY"):
        print("ALPACA_API_KEY is not set, so there is nothing to do yet. See README.md.")
        return
    if args.live and os.getenv("ALPACA_LIVE_CONFIRM") != "yes":
        sys.exit("Live trading needs --live AND the environment variable ALPACA_LIVE_CONFIRM=yes.")
    if args.live and args.deposit:
        sys.exit("--deposit is for paper testing. Real deposits are read from the account.")

    broker = AlpacaBroker(args.live)
    print(f"{'LIVE' if args.live else 'Paper'} account, {'executing' if args.execute else 'dry run'}")
    if args.execute and not broker.is_open():
        print("Market is closed. Nothing done.")
        return
    targets, urgent = gather_targets()
    ledger, prices, trades = run(broker, load_ledger(), targets, args.execute, args.deposit,
                                 args.live, urgent)
    report(ledger, prices, trades)
    if not args.execute:
        print("\nDry run. Nothing was sent or saved. Add --execute to trade.")
        return
    LEDGER_PATH.write_text(json.dumps(ledger, indent=1, sort_keys=True))
    record_history(ledger, prices)
    update_readme(ledger)


if __name__ == "__main__":
    main()
