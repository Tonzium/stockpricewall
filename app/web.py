"""FastAPI app: browser view, PNG endpoint for the e-paper client, JSON, health.

Rendered PNGs are cached per (width, height, palette, snapshot timestamp), so
an e-paper client polling every minute costs one dict lookup.
"""

from __future__ import annotations

import html
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates

from . import colors
from .config import Settings, load_settings
from .fetch import load_snapshot
from .render_png import render
from .treemap import expand_sectors, layout

settings: Settings = load_settings()
app = FastAPI(title="stockpricewall")
templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")

_png_cache: dict[tuple, bytes] = {}


def _snapshot_or_503() -> dict:
    snapshot = load_snapshot(settings)
    if snapshot is None:
        raise HTTPException(503, "No snapshot yet - first fetch still running")
    return snapshot


def _svg_map(snapshot: dict, width: int, height: int) -> str:
    """Server-side SVG for the browser: gradient colors, native hover tooltips."""
    stocks = expand_sectors(snapshot["stocks"], settings.split_sectors)
    sector_rects, tiles = layout(stocks, width, height, header_px=14)
    parts = [
        f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="Arial, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="{colors.to_hex(colors.FULL_BG)}"/>',
    ]
    for t in tiles:
        fill = colors.to_hex(colors.full_color(t.pct))
        tip = html.escape(f"{t.name} ({t.ticker}) {t.pct:+.2f}%  "
                          f"cap ${t.cap / 1e9:,.0f}B")
        parts.append(
            f'<g class="tile"><rect x="{t.x:.1f}" y="{t.y:.1f}" width="{t.w:.1f}" '
            f'height="{t.h:.1f}" fill="{fill}" stroke="{colors.to_hex(colors.FULL_BG)}" '
            f'stroke-width="1"><title>{tip}</title></rect>'
        )
        font_size = max(0, min(t.h * 0.4, t.w / (len(t.ticker) * 0.68)))
        if font_size >= 8:
            cx, cy = t.x + t.w / 2, t.y + t.h / 2
            show_pct = font_size >= 13 and t.h > font_size * 2.4
            ty = cy - font_size * 0.35 if show_pct else cy + font_size * 0.35
            parts.append(
                f'<text x="{cx:.1f}" y="{ty:.1f}" font-size="{min(font_size, 36):.0f}" '
                f'fill="#fff" text-anchor="middle">{t.ticker}</text>')
            if show_pct:
                parts.append(
                    f'<text x="{cx:.1f}" y="{cy + font_size * 0.85:.1f}" '
                    f'font-size="{min(font_size, 36) * 0.6:.0f}" fill="#fff" '
                    f'opacity="0.85" text-anchor="middle">{t.pct:+.1f}%</text>')
        parts.append('</g>')
    for sr in sector_rects:
        parts.append(
            f'<rect x="{sr.x:.1f}" y="{sr.y:.1f}" width="{sr.w:.1f}" '
            f'height="{sr.h:.1f}" fill="none" stroke="#0c0d10" stroke-width="2"/>')
        parts.append(
            f'<rect x="{sr.x:.1f}" y="{sr.y:.1f}" width="{sr.w:.1f}" height="14" '
            f'fill="#0c0d10"/>'
            f'<text x="{sr.x + 4:.1f}" y="{sr.y + 11:.1f}" font-size="10" '
            f'fill="#bec3cd">{html.escape(sr.sector.upper())}</text>')
    parts.append("</svg>")
    return "".join(parts)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    snapshot = _snapshot_or_503()
    svg = _svg_map(snapshot, 1600, 900)
    age_min = (time.time() - snapshot["generated_at"]) / 60
    return templates.TemplateResponse(request, "map.html", {
        "svg": svg,
        "count": len(snapshot["stocks"]),
        "age_min": f"{age_min:.0f}",
        "generated": time.strftime("%Y-%m-%d %H:%M",
                                   time.localtime(snapshot["generated_at"])),
    })


@app.get("/map.png")
def map_png(
    w: int = Query(default=None, ge=100, le=4000),
    h: int = Query(default=None, ge=100, le=4000),
    palette: str = Query(default="acep7", pattern="^(full|acep7)$"),
):
    snapshot = _snapshot_or_503()
    w = w or settings.default_width
    h = h or settings.default_height
    key = (w, h, palette, snapshot["generated_at"])
    if key not in _png_cache:
        for old in [k for k in _png_cache if k[3] != snapshot["generated_at"]]:
            del _png_cache[old]
        _png_cache[key] = render(snapshot, w, h, palette,
                                 split_sectors=tuple(settings.split_sectors))
    return Response(_png_cache[key], media_type="image/png")


@app.get("/api/snapshot.json")
def snapshot_json():
    return JSONResponse(_snapshot_or_503())


@app.get("/healthz")
def healthz():
    snapshot = load_snapshot(settings)
    if snapshot is None:
        return JSONResponse({"status": "no-snapshot"}, status_code=503)
    age = time.time() - snapshot["generated_at"]
    return {
        "status": "ok" if age < 24 * 3600 else "stale",
        "snapshot_age_seconds": round(age),
        "tickers": len(snapshot["stocks"]),
    }
