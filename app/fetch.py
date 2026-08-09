"""Fetch prices and market caps via yfinance and write data/snapshot.json.

Prices come from one batched yf.download call. Market caps move slowly and are
expensive to fetch (one HTTP call per ticker), so they are cached separately
and refreshed at most once per marketcap_max_age_hours.

snapshot.json is written atomically (temp file + rename) so readers never see
a partial file; if a fetch cycle fails entirely, the previous snapshot stays
in place and the service keeps serving it.
"""

from __future__ import annotations

import json
import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf

from .config import Settings
from .universe import get_universe

log = logging.getLogger(__name__)


def _fetch_prices(tickers: list[str]) -> dict[str, tuple[float, float]]:
    """Return {ticker: (last_price, prev_close)} from daily bars.

    period="5d" tolerates holidays/weekends; the last row is today's live bar
    during market hours, so last vs. previous row gives the daily % change.
    """
    data = yf.download(
        tickers, period="5d", interval="1d",
        group_by="ticker", threads=True, progress=False, auto_adjust=False,
    )
    out: dict[str, tuple[float, float]] = {}
    for ticker in tickers:
        try:
            closes = data[ticker]["Close"].dropna()
        except KeyError:
            continue
        if len(closes) < 2:
            continue
        last, prev = float(closes.iloc[-1]), float(closes.iloc[-2])
        if math.isfinite(last) and math.isfinite(prev) and prev > 0:
            out[ticker] = (last, prev)
    return out


def _fetch_market_caps(settings: Settings, tickers: list[str]) -> dict[str, float]:
    cached = {"fetched_at": 0, "caps": {}}
    if settings.marketcaps_path.exists():
        with open(settings.marketcaps_path, encoding="utf-8") as f:
            cached = json.load(f)

    max_age = settings.marketcap_max_age_hours * 3600
    cache_fresh = time.time() - cached["fetched_at"] < max_age
    # Fresh cache: only top up tickers that failed last time (Yahoo rate
    # limits burst traffic, so partial results are normal). Stale: fetch all.
    to_fetch = ([t for t in tickers if t not in cached["caps"]] if cache_fresh
                else list(tickers))
    if not to_fetch:
        return cached["caps"]

    log.info("Fetching market caps for %d tickers (slow, ~1 call each)", len(to_fetch))

    def one(ticker: str) -> tuple[str, float | None]:
        try:
            cap = yf.Ticker(ticker).fast_info["marketCap"]
            return ticker, float(cap) if cap else None
        except Exception:
            return ticker, None

    caps = dict(cached["caps"])
    remaining = to_fetch
    for attempt, workers in enumerate((8, 4)):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for ticker, cap in pool.map(one, remaining):
                if cap:
                    caps[ticker] = cap
        remaining = [t for t in remaining if t not in caps]
        if not remaining:
            break
        log.info("Retrying %d rate-limited tickers", len(remaining))
        time.sleep(10)

    tmp = settings.marketcaps_path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({
            "fetched_at": cached["fetched_at"] if cache_fresh else time.time(),
            "caps": caps,
        }, f)
    tmp.replace(settings.marketcaps_path)
    return caps


def refresh_snapshot(settings: Settings) -> dict:
    """Fetch everything and write snapshot.json. Returns the snapshot dict."""
    universe = get_universe(settings)
    tickers = [c["ticker"] for c in universe]

    prices = _fetch_prices(tickers)
    caps = _fetch_market_caps(settings, tickers)

    stocks = []
    for company in universe:
        ticker = company["ticker"]
        if ticker not in prices or ticker not in caps:
            continue
        last, prev = prices[ticker]
        stocks.append({
            **company,
            "price": round(last, 4),
            "prev_close": round(prev, 4),
            "pct_change": round((last / prev - 1) * 100, 2),
            "market_cap": caps[ticker],
        })

    if len(stocks) < len(universe) * 0.5:
        raise RuntimeError(
            f"Only {len(stocks)}/{len(universe)} tickers resolved - refusing to "
            "overwrite the last good snapshot"
        )

    snapshot = {"generated_at": time.time(), "stocks": stocks}
    tmp = settings.snapshot_path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snapshot, f)
    tmp.replace(settings.snapshot_path)
    log.info("Snapshot written: %d stocks", len(stocks))
    return snapshot


def load_snapshot(settings: Settings) -> dict | None:
    if not settings.snapshot_path.exists():
        return None
    with open(settings.snapshot_path, encoding="utf-8") as f:
        return json.load(f)


if __name__ == "__main__":
    from .config import load_settings
    logging.basicConfig(level=logging.INFO)
    snap = refresh_snapshot(load_settings())
    top = sorted(snap["stocks"], key=lambda s: -s["market_cap"])[:5]
    for s in top:
        print(f"{s['ticker']:6} {s['price']:>10.2f} {s['pct_change']:>+6.2f}% "
              f"cap={s['market_cap'] / 1e12:.2f}T {s['sector']}")
