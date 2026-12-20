#!/usr/bin/env python3
"""
research_data.py  --  data packs for the scheduled Claude research run (see PLAYBOOK.md).
Free public sources only: Wikipedia for the S&P 500 list, Yahoo Finance (unofficial,
through the yfinance package) for fundamentals, headlines and market caps.

    python research_data.py table sp500          # data_pack/sp500_table.csv, one row per company
    python research_data.py table ww3            # data_pack/ww3_table.csv
    python research_data.py detail NVDA AVGO ... # data_pack/detail.json: fundamentals + headlines
    python research_data.py caps APP PG AZN ...  # prints market caps, largest first

Checked on 2026-12-20 against live Wikipedia and Yahoo for a handful of tickers.
A full 500-company table takes several minutes and Yahoo may rate-limit it.
"""
import csv
import io
import json
import sys
import time
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent / "data_pack"
USER_AGENT = "portfolio-bot/0.2 (personal research script)"

# Starting universe for our WW3 version: defense primes, aerospace suppliers, space,
# drones, defense IT and cybersecurity. Edit freely; the research run only scores this list.
WW3_UNIVERSE = [
    "LMT", "RTX", "NOC", "GD", "LHX", "HII", "BA", "TXT", "HWM", "TDG", "HEI", "CW",
    "BWXT", "KTOS", "AVAV", "MRCY", "CRS", "TTMI", "ATI", "LDOS", "BAH", "CACI", "SAIC",
    "PLTR", "RKLB", "PL", "BKSY", "AXON", "PANW", "CRWD", "FTNT", "ZS",
]

# Compact row for the first-pass table.
TABLE_FIELDS = [
    "sector", "marketCap", "currentPrice", "fiftyTwoWeekHigh", "fiftyTwoWeekLow",
    "twoHundredDayAverage", "trailingPE", "forwardPE", "priceToSalesTrailing12Months",
    "enterpriseToEbitda", "profitMargins", "operatingMargins", "returnOnEquity",
    "revenueGrowth", "earningsQuarterlyGrowth", "debtToEquity", "freeCashflow", "beta",
    "shortPercentOfFloat", "dividendYield", "targetMeanPrice", "recommendationKey",
]

# Fuller set for the shortlist, a subset of the 97 Yahoo fields in the Grok white paper.
DETAIL_FIELDS = TABLE_FIELDS + [
    "longName", "industry", "fiftyDayAverage", "trailingPegRatio", "priceToBook",
    "grossMargins", "returnOnAssets", "totalCash", "totalDebt", "currentRatio",
    "operatingCashflow", "numberOfAnalystOpinions", "overallRisk",
]


def yahoo_symbol(symbol):
    return symbol.replace(".", "-")     # BRK.B is BRK-B on Yahoo


def sp500_symbols():
    import pandas as pd
    import requests
    html = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
                        headers={"User-Agent": USER_AGENT}, timeout=30).text
    return sorted(pd.read_html(io.StringIO(html))[0]["Symbol"].astype(str).tolist())


def fetch(symbol, fields, with_news=False):
    import yfinance as yf
    ticker = yf.Ticker(yahoo_symbol(symbol))
    info = ticker.info or {}
    row = {"symbol": symbol}
    row.update({k: info.get(k) for k in fields if info.get(k) is not None})
    if with_news:
        row["headlines"] = []
        for item in (ticker.news or [])[:10]:
            content = item.get("content", item)
            if content.get("title"):
                row["headlines"].append({
                    "date": str(content.get("pubDate") or "")[:10],
                    "text": (content["title"] + ". " + (content.get("summary") or ""))[:300],
                })
    return row


def short(value):
    """Round floats so the table stays small enough to read in one pass."""
    return f"{value:.4g}" if isinstance(value, float) else value


def build_table(name):
    symbols = sp500_symbols() if name == "sp500" else WW3_UNIVERSE
    PACK_DIR.mkdir(exist_ok=True)
    path, failed = PACK_DIR / f"{name}_table.csv", []
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["symbol"] + TABLE_FIELDS)
        writer.writeheader()
        for i, symbol in enumerate(symbols):
            try:
                row = fetch(symbol, TABLE_FIELDS)
                writer.writerow({k: short(v) for k, v in row.items()})
            except Exception as err:
                failed.append(symbol)
                print(f"  {symbol}: skipped ({type(err).__name__})", file=sys.stderr)
            if i % 25 == 24:
                time.sleep(2)               # be gentle with Yahoo
    print(f"wrote {path} ({len(symbols) - len(failed)} of {len(symbols)} companies)")
    if failed:
        print("missing:", " ".join(failed))


def build_detail(symbols):
    PACK_DIR.mkdir(exist_ok=True)
    rows = []
    for symbol in symbols:
        try:
            rows.append(fetch(symbol.upper(), DETAIL_FIELDS, with_news=True))
        except Exception as err:
            print(f"  {symbol}: skipped ({type(err).__name__})", file=sys.stderr)
    path = PACK_DIR / "detail.json"
    path.write_text(json.dumps(rows, indent=1))
    print(f"wrote {path} ({len(rows)} of {len(symbols)} companies)")


def print_caps(symbols):
    caps = []
    for symbol in symbols:
        try:
            caps.append((fetch(symbol.upper(), ["marketCap"]).get("marketCap") or 0, symbol.upper()))
        except Exception:
            caps.append((0, symbol.upper()))
    for cap, symbol in sorted(caps, reverse=True):
        print(f"{symbol}\t{cap:,.0f}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "table" and args[1] in ("sp500", "ww3"):
        build_table(args[1])
    elif len(args) >= 2 and args[0] == "detail":
        build_detail(args[1:])
    elif len(args) >= 2 and args[0] == "caps":
        print_caps(args[1:])
    else:
        sys.exit(__doc__)
