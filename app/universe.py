"""Ticker universe: S&P 500 constituents scraped from Wikipedia, cached on disk.

The S&P 500 covers roughly 80% of total US market cap; on a market-cap-weighted
treemap anything smaller is invisible anyway, so this list gives the full-market
look without scraping thousands of symbols. Extra tickers from config are
appended under a synthetic "Watchlist" sector.
"""

from __future__ import annotations

import json
import logging
import re
import time
from io import StringIO

import pandas as pd
import requests
import yfinance as yf

from .config import Settings

log = logging.getLogger(__name__)

WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
USER_AGENT = "stockpricewall/1.0 (self-hosted market map; https://github.com/)"


def _scrape_sp500() -> list[dict]:
    resp = requests.get(WIKI_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    tables = pd.read_html(StringIO(resp.text))
    table = next(t for t in tables if "Symbol" in t.columns)
    companies = []
    for _, row in table.iterrows():
        companies.append({
            # Yahoo uses dashes where the official symbol has dots (BRK.B -> BRK-B)
            "ticker": str(row["Symbol"]).strip().upper().replace(".", "-"),
            "name": str(row["Security"]).strip(),
            "sector": str(row["GICS Sector"]).strip(),
            "industry": str(row["GICS Sub-Industry"]).strip(),
        })
    if len(companies) < 400:
        raise ValueError(f"Wikipedia table looks wrong: only {len(companies)} rows")
    return companies


_CLASS_RE = re.compile(r"\s*\(class\s+[a-z]\)$", re.IGNORECASE)


def _dedupe_share_classes(companies: list[dict]) -> list[dict]:
    """Drop duplicate share classes (GOOGL/GOOG, FOXA/FOX, NWSA/NWS).

    Yahoo reports the whole company's market cap for every share class, so
    keeping both would double the company's tile area on the map. Keep the
    first class listed and strip the "(Class X)" suffix from its name.
    """
    seen: set[str] = set()
    out = []
    for c in companies:
        base = _CLASS_RE.sub("", c["name"])
        if base in seen:
            continue
        seen.add(base)
        out.append({**c, "name": base})
    return out


def get_universe(settings: Settings, force: bool = False) -> list[dict]:
    """Return the list of companies, scraping at most once per universe_max_age_days."""
    cached = None
    if settings.universe_path.exists():
        with open(settings.universe_path, encoding="utf-8") as f:
            cached = json.load(f)

    max_age = settings.universe_max_age_days * 86400
    if cached and not force and time.time() - cached["fetched_at"] < max_age:
        companies = cached["companies"]
    else:
        try:
            companies = _scrape_sp500()
            tmp = settings.universe_path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"fetched_at": time.time(), "companies": companies}, f)
            tmp.replace(settings.universe_path)
            log.info("Universe refreshed from Wikipedia: %d companies", len(companies))
        except Exception:
            if cached is None:
                raise
            log.exception("Universe scrape failed, using cached list")
            companies = cached["companies"]

    companies = _dedupe_share_classes(companies)

    known = {c["ticker"] for c in companies}
    extras = [t.upper() for t in settings.extra_tickers if t.upper() not in known]
    if extras:
        companies = companies + _lookup_extras(settings, extras)
    return companies


# Yahoo's sector/industry taxonomy differs from GICS (which the Wikipedia
# S&P 500 list uses). Normalize the common ones so extra tickers group with
# their index peers instead of forming near-duplicate groups.
_YAHOO_TO_GICS_SECTOR = {
    "Technology": "Information Technology",
    "Financial Services": "Financials",
    "Healthcare": "Health Care",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Basic Materials": "Materials",
}
_YAHOO_TO_GICS_INDUSTRY = {
    "Semiconductor Equipment & Materials": "Semiconductor Materials & Equipment",
    "Communication Equipment": "Communications Equipment",
    "Software - Infrastructure": "Systems Software",
    "Software - Application": "Application Software",
    "Consumer Electronics": "Technology Hardware, Storage & Peripherals",
    "Internet Content & Information": "Interactive Media & Services",
}


def _lookup_extras(settings: Settings, tickers: list[str]) -> list[dict]:
    """Resolve name/sector/industry for extra tickers via Yahoo, cached on disk.

    Placing extras in their real sector lets a not-yet-in-the-index company
    (e.g. a fresh IPO like SPCX) sit next to its peers instead of in a fake
    "Watchlist" group. Watchlist remains the fallback when Yahoo has no
    sector (ETFs, some foreign listings).
    """
    cache_path = settings.data_dir / "extra_meta.json"
    cache: dict[str, dict] = {}
    if cache_path.exists():
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)

    out = []
    changed = False
    for ticker in tickers:
        if ticker in cache:
            out.append(cache[ticker])
            continue
        meta = {"ticker": ticker, "name": ticker,
                "sector": "Watchlist", "industry": "Watchlist"}
        try:
            info = yf.Ticker(ticker).info
            meta["name"] = info.get("longName") or info.get("shortName") or ticker
            sector = info.get("sector") or meta["sector"]
            industry = info.get("industry") or meta["industry"]
            meta["sector"] = _YAHOO_TO_GICS_SECTOR.get(sector, sector)
            meta["industry"] = _YAHOO_TO_GICS_INDUSTRY.get(industry, industry)
            cache[ticker] = meta  # only cache successful lookups
            changed = True
        except Exception:
            log.exception("Yahoo lookup failed for extra ticker %s", ticker)
        out.append(meta)

    if changed:
        tmp = cache_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f)
        tmp.replace(cache_path)
    return out


if __name__ == "__main__":
    from .config import load_settings
    logging.basicConfig(level=logging.INFO)
    universe = get_universe(load_settings(), force=True)
    print(f"{len(universe)} companies, e.g. {universe[:3]}")
