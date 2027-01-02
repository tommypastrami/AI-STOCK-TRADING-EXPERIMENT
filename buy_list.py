"""Buy and sell list for an owner who places the orders by hand.

    python buy_list.py --deposit 325            # print the lists
    python buy_list.py --deposit 325 --record   # print them and write them to the log

It needs no broker keys and places no orders. It uses the same targets, sleeve shares
and selling rule as portfolio_bot.py.

Buy list: the deposit is split across the sleeves by SHARES, then across each sleeve's
targets by weight. The same ticker in several sleeves becomes one line.

Sell list: the script cannot see the brokerage account. It works from
research/buy-log.csv, which records what earlier buy lists said to buy and at what
price, and assumes those orders were placed. A holding that has left its sleeve's
targets is listed to sell
  - at once, if it is worth less than was paid for it (or the research run marked it
    sell_now), and
  - otherwise only for the part held more than one year.
Gains and losses here are estimates from closing prices. The brokerage's own figures
are the ones that count. The diversification sleeve is never listed.

Needs: pip install -r requirements.txt -r requirements-research.txt
"""
import argparse
import contextlib
import csv
import datetime as dt
import io
import sys
from pathlib import Path

import portfolio_bot as bot

LOG_PATH = Path(__file__).parent / "research" / "buy-log.csv"
FIELDS = ["bought_on", "sleeve", "symbol", "dollars", "price", "sold_on"]


def latest_prices(symbols):
    """Last closing price for each symbol, from Yahoo. Symbols with no price are left out."""
    import yfinance as yf
    if not symbols:
        return {}
    yahoo = {s: s.replace(".", "-") for s in symbols}
    data = yf.download(sorted(set(yahoo.values())), period="5d", auto_adjust=False,
                       progress=False)["Close"].ffill()
    out = {}
    for symbol, y in yahoo.items():
        try:
            value = float(data[y].iloc[-1])
        except Exception:
            continue
        if value == value and value > 0:
            out[symbol] = value
    return out


def read_log(path):
    if not path.exists():
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def write_log(path, rows):
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def buy_list(targets, deposit):
    """Returns (orders, pieces, skipped). orders: {symbol: dollars} of at least $1.
    pieces: [(sleeve, symbol, dollars)] making up those orders. skipped: {symbol: dollars}."""
    total_share = sum(bot.SHARES.values())
    pieces = []
    for sleeve, weights in targets.items():
        money = deposit * bot.SHARES[sleeve] / total_share
        for symbol, weight in weights.items():
            pieces.append((sleeve, symbol, money * weight))
    combined = {}
    for _, symbol, dollars in pieces:
        combined[symbol] = combined.get(symbol, 0.0) + dollars
    orders = {s: round(d, 2) for s, d in combined.items() if d >= bot.MIN_TRADE_USD}
    skipped = {s: round(d, 2) for s, d in combined.items() if d < bot.MIN_TRADE_USD}
    pieces = [(sl, s, round(d, 2)) for sl, s, d in pieces if s in orders]
    return orders, pieces, skipped


def sell_list(rows, targets, urgent, prices):
    """Returns (sells, waiting, notes). Each sell: dict with sleeve, symbol, dollars (value
    now), gain, reason, rows (the log rows it covers)."""
    held = {}
    for row in rows:
        if not row["sold_on"]:
            held.setdefault((row["sleeve"], row["symbol"]), []).append(row)
    sells, waiting, notes = [], [], []
    for (sleeve, symbol), lots in sorted(held.items()):
        if bot.SELL_POLICY.get(sleeve) == "never":
            continue
        if sleeve not in targets:
            notes.append(f"{sleeve} has no targets this run, so nothing in it is listed to sell.")
            continue
        flagged = symbol in urgent.get(sleeve, [])
        if symbol in targets[sleeve] and not flagged:
            continue
        price = prices.get(symbol)
        if price is None or any(not lot["price"] for lot in lots):
            notes.append(f"{symbol} ({sleeve}) left the targets but has no price here; check it by hand.")
            continue
        value = lambda lot: float(lot["dollars"]) * price / float(lot["price"])
        cost = sum(float(lot["dollars"]) for lot in lots)
        worth = sum(value(lot) for lot in lots)
        if flagged or worth < cost:
            reason = "research run marked it sell now" if flagged else "below what was paid"
            sells.append({"sleeve": sleeve, "symbol": symbol, "dollars": worth, "gain": worth - cost,
                          "reason": reason, "rows": lots})
            continue
        old = [lot for lot in lots if bot.is_long_term(lot["bought_on"])]
        young = [lot for lot in lots if not bot.is_long_term(lot["bought_on"])]
        if old:
            part = sum(value(lot) for lot in old)
            sells.append({"sleeve": sleeve, "symbol": symbol, "dollars": part,
                          "gain": part - sum(float(lot["dollars"]) for lot in old),
                          "reason": f"held over a year (bought on or before {max(l['bought_on'] for l in old)})",
                          "rows": old})
        if young:
            first = dt.date.fromisoformat(min(lot["bought_on"] for lot in young))
            try:
                ready = first.replace(year=first.year + 1) + dt.timedelta(days=1)
            except ValueError:
                ready = dt.date(first.year + 1, 3, 2)
            part = sum(value(lot) for lot in young)
            waiting.append({"sleeve": sleeve, "symbol": symbol, "dollars": part,
                            "gain": part - sum(float(lot["dollars"]) for lot in young), "from": ready})
    return sells, waiting, sorted(set(notes))


def money(value):
    return f"{'-' if value < -0.005 else ''}${abs(value):,.2f}"


def main():
    parser = argparse.ArgumentParser(description="Buy and sell list for placing orders by hand.")
    parser.add_argument("--deposit", type=float, default=325.0, help="dollars to invest this month")
    parser.add_argument("--record", action="store_true",
                        help="write this month's buys and sells to research/buy-log.csv")
    parser.add_argument("--log", default=str(LOG_PATH), help=argparse.SUPPRESS)
    args = parser.parse_args()
    log_path = Path(args.log)

    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        targets, urgent = bot.gather_targets()
    print(captured.getvalue().strip(), file=sys.stderr)

    rows = read_log(log_path)
    today = bot.today().isoformat()
    if args.record and any(row["bought_on"] == today for row in rows):
        sys.exit(f"{log_path.name} already has buys dated {today}; not recording twice.")

    orders, pieces, skipped = buy_list(targets, args.deposit)
    open_symbols = {row["symbol"] for row in rows if not row["sold_on"]}
    prices = latest_prices(set(orders) | open_symbols)
    sells, waiting, notes = sell_list(rows, targets, urgent, prices)

    print(f"## Buy list for {money(args.deposit)} ({today})\n")
    missing = sorted(set(bot.SHARES) - set(targets))
    if missing:
        print(f"No targets for: {', '.join(missing)}. Their share of the deposit is not in this list.\n")
    print("| Ticker | Dollars | Sleeves |\n|---|---:|---|")
    for symbol in sorted(orders):
        where = ", ".join(sl for sl, s, _ in pieces if s == symbol)
        print(f"| {symbol} | {money(orders[symbol])} | {where} |")
    print(f"\n{len(orders)} orders, {money(sum(orders.values()))} in total.", end=" ")
    if skipped:
        print(f"Left out because they are under $1: "
              + ", ".join(f"{s} ({money(d)})" for s, d in sorted(skipped.items())) + ".")
    else:
        print()
    no_price = sorted(s for s in orders if s not in prices)
    if no_price:
        print(f"\nNo price found for: {', '.join(no_price)}. They are on the list but will not be tracked for selling.")

    print("\n## Sell list\n")
    if not rows:
        print("Nothing. The log has no earlier buys.")
    elif not sells:
        print("Nothing to sell this month.")
    else:
        print("| Ticker | Sleeve | About | Estimated gain | Why |\n|---|---|---:|---:|---|")
        for s in sells:
            print(f"| {s['symbol']} | {s['sleeve']} | {money(s['dollars'])} | {money(s['gain'])} | {s['reason']} |")
    if waiting:
        print("\nLeft the targets but in profit, so held until they pass one year:\n")
        print("| Ticker | Sleeve | About | Estimated gain | Sell from |\n|---|---|---:|---:|---|")
        for w in waiting:
            print(f"| {w['symbol']} | {w['sleeve']} | {money(w['dollars'])} | {money(w['gain'])} | {w['from']} |")
    for note in notes:
        print(f"\nNote: {note}")
    if rows:
        print("\nAmounts are estimates from closing prices and assume every earlier list was "
              "bought in full. Check each position's real gain or loss at the brokerage before selling.")

    if args.record:
        for s in sells:
            for row in s["rows"]:
                row["sold_on"] = today
        for sleeve, symbol, dollars in pieces:
            price = prices.get(symbol)
            rows.append({"bought_on": today, "sleeve": sleeve, "symbol": symbol, "dollars": f"{dollars:.2f}",
                         "price": f"{price:.4f}" if price else "", "sold_on": ""})
        write_log(log_path, rows)
        print(f"\nRecorded in {log_path.name}.", file=sys.stderr)


if __name__ == "__main__":
    main()
