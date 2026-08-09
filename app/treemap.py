"""Pure treemap geometry - no drawing here.

Two-level squarified layout: sectors are squarified onto the canvas sized by
their summed market cap, then each sector's stocks are squarified inside the
sector rectangle. Both the SVG (browser) and PNG (e-paper) renderers consume
the exact same rectangles.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

import squarify

# Industries below this share of their sector's cap merge into "Other <sector>"
# when the sector is split - a top-level group needs room for a header strip.
SPLIT_MIN_SHARE = 0.02

# Display names for long GICS sub-industry names (header strips are narrow).
SHORT_NAMES = {
    "Technology Hardware, Storage & Peripherals": "Tech Hardware",
    "Semiconductor Materials & Equipment": "Semi Equipment",
    "Systems Software": "Software Infra",
    "Application Software": "Software Apps",
    "Communications Equipment": "Comm Equipment",
}

SHORT_SECTOR = {"Information Technology": "Tech"}


def expand_sectors(stocks: list[dict], split_sectors: Iterable[str]) -> list[dict]:
    """Replace each listed sector with its sub-industries as top-level groups.

    Industries smaller than SPLIT_MIN_SHARE of the sector merge into a single
    "Other <sector>" group so the map doesn't fill with unreadable slivers.
    """
    split = set(split_sectors or ())
    if not split:
        return stocks

    sector_cap: dict[str, float] = defaultdict(float)
    industry_cap: dict[tuple[str, str], float] = defaultdict(float)
    for s in stocks:
        if s["sector"] in split:
            sector_cap[s["sector"]] += s["market_cap"]
            industry_cap[(s["sector"], s["industry"])] += s["market_cap"]

    out = []
    for s in stocks:
        if s["sector"] not in split:
            out.append(s)
            continue
        if (industry_cap[(s["sector"], s["industry"])]
                < SPLIT_MIN_SHARE * sector_cap[s["sector"]]):
            group = f"Other {SHORT_SECTOR.get(s['sector'], s['sector'])}"
        else:
            group = SHORT_NAMES.get(s["industry"], s["industry"])
        out.append({**s, "sector": group})
    return out


@dataclass
class Tile:
    ticker: str
    name: str
    sector: str
    pct: float
    cap: float
    x: float
    y: float
    w: float
    h: float


@dataclass
class SectorRect:
    sector: str
    cap: float
    x: float
    y: float
    w: float
    h: float


def layout(stocks: list[dict], width: float, height: float,
           header_px: float = 0.0) -> tuple[list[SectorRect], list[Tile]]:
    """Compute sector rects and stock tiles for a canvas of width x height.

    header_px reserves a strip at the top of each sector rect for its name
    label; stocks are laid out below the strip.
    """
    by_sector: dict[str, list[dict]] = {}
    for s in stocks:
        if s["market_cap"] and s["market_cap"] > 0:
            by_sector.setdefault(s["sector"], []).append(s)

    sectors = sorted(by_sector.items(),
                     key=lambda kv: -sum(s["market_cap"] for s in kv[1]))
    sector_caps = [sum(s["market_cap"] for s in group) for _, group in sectors]

    sized = squarify.normalize_sizes(sector_caps, width, height)
    sector_rects_raw = squarify.squarify(sized, 0, 0, width, height)

    sector_rects: list[SectorRect] = []
    tiles: list[Tile] = []
    for (sector, group), cap, rect in zip(sectors, sector_caps, sector_rects_raw):
        sector_rects.append(SectorRect(
            sector=sector, cap=cap,
            x=rect["x"], y=rect["y"], w=rect["dx"], h=rect["dy"],
        ))

        inner_y = rect["y"] + min(header_px, rect["dy"] * 0.5)
        inner_h = rect["y"] + rect["dy"] - inner_y
        if inner_h <= 0 or rect["dx"] <= 0:
            continue

        group = sorted(group, key=lambda s: -s["market_cap"])
        sizes = squarify.normalize_sizes(
            [s["market_cap"] for s in group], rect["dx"], inner_h)
        for stock, r in zip(group, squarify.squarify(sizes, rect["x"], inner_y,
                                                     rect["dx"], inner_h)):
            tiles.append(Tile(
                ticker=stock["ticker"], name=stock["name"], sector=sector,
                pct=stock["pct_change"], cap=stock["market_cap"],
                x=r["x"], y=r["y"], w=r["dx"], h=r["dy"],
            ))
    return sector_rects, tiles
