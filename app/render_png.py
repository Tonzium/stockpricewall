"""Render a snapshot to a PNG with Pillow.

palette="full"  : finviz-style gradient on a dark canvas (browser/testing).
palette="acep7" : flat bucketed ACeP colors on white, black borders and
                  black/white text only - ready to push to a 7-color e-paper
                  panel without further quantization.
"""

from __future__ import annotations

import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from . import colors
from .treemap import expand_sectors, layout

FONT_CANDIDATES = [
    "arialbd.ttf", "arial.ttf",                      # Windows
    "DejaVuSans-Bold.ttf", "DejaVuSans.ttf",         # Linux
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

SECTOR_HEADER_PX = 13


@lru_cache(maxsize=64)
def _font(size: int) -> ImageFont.ImageFont:
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    return right - left, bottom - top


def render(snapshot: dict, width: int, height: int, palette: str = "full",
           split_sectors: tuple[str, ...] = ()) -> bytes:
    acep = palette == "acep7"
    bg = colors.ACEP["white"] if acep else colors.FULL_BG
    border = colors.ACEP["black"] if acep else colors.FULL_BG

    stocks = expand_sectors(snapshot["stocks"], split_sectors)
    sector_rects, tiles = layout(stocks, width, height,
                                 header_px=SECTOR_HEADER_PX)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    for t in tiles:
        if acep:
            fill, text_color = colors.acep_color(t.pct)
        else:
            fill = colors.full_color(t.pct)
            text_color = (255, 255, 255)
        x0, y0 = round(t.x), round(t.y)
        x1, y1 = round(t.x + t.w), round(t.y + t.h)
        if x1 <= x0 or y1 <= y0:
            continue
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=border, width=1)

        # Labels only when they fit: ticker first, % change if there's room.
        # Start from a size guess and shrink until the measured text fits.
        tw, th = x1 - x0, y1 - y0
        font_size = min(int(th * 0.42), int(tw / (len(t.ticker) * 0.68)), 40)
        font = label_w = label_h = None
        while font_size >= 8:
            font = _font(font_size)
            label_w, label_h = _text_size(draw, t.ticker, font)
            if label_w <= tw - 2 and label_h <= th - 2:
                break
            font_size -= 2
        else:
            continue

        pct_text = f"{t.pct:+.1f}%"
        pct_font = _font(max(7, int(font.size * 0.62)))
        pct_w, pct_h = _text_size(draw, pct_text, pct_font)
        show_pct = pct_w <= tw - 2 and label_h + pct_h + 3 <= th - 2

        total_h = label_h + (pct_h + 2 if show_pct else 0)
        ty = y0 + (th - total_h) / 2
        draw.text((x0 + (tw - label_w) / 2, ty), t.ticker,
                  fill=text_color, font=font)
        if show_pct:
            draw.text((x0 + (tw - pct_w) / 2, ty + label_h + 2), pct_text,
                      fill=text_color, font=pct_font)

    # Sector borders and header labels on top of the tiles.
    header_font = _font(10)
    for sr in sector_rects:
        x0, y0 = round(sr.x), round(sr.y)
        x1, y1 = round(sr.x + sr.w), round(sr.y + sr.h)
        draw.rectangle([x0, y0, x1, y1],
                       outline=colors.ACEP["black"] if acep else (12, 13, 16),
                       width=2)
        name = sr.sector.upper()
        name_w, name_h = _text_size(draw, name, header_font)
        if name_w > sr.w - 6:
            name = name[: max(0, int((sr.w - 6) / max(1, name_w / len(name))))]
            if not name:
                continue
            name_w, name_h = _text_size(draw, name, header_font)
        strip_h = SECTOR_HEADER_PX
        if acep:
            draw.rectangle([x0, y0, x1, min(y1, y0 + strip_h)],
                           fill=colors.ACEP["black"])
            draw.text((x0 + 3, y0 + 1), name, fill=colors.ACEP["white"],
                      font=header_font)
        else:
            draw.rectangle([x0, y0, x1, min(y1, y0 + strip_h)], fill=(12, 13, 16))
            draw.text((x0 + 3, y0 + 1), name, fill=(190, 195, 205),
                      font=header_font)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


if __name__ == "__main__":
    import logging
    from .config import load_settings
    from .fetch import load_snapshot, refresh_snapshot

    logging.basicConfig(level=logging.INFO)
    settings = load_settings()
    snapshot = load_snapshot(settings) or refresh_snapshot(settings)
    for pal, name in (("full", "map_full.png"), ("acep7", "map_acep7.png")):
        png = render(snapshot, settings.default_width, settings.default_height, pal,
                     split_sectors=tuple(settings.split_sectors))
        with open(settings.data_dir / name, "wb") as f:
            f.write(png)
        print(f"wrote data/{name} ({len(png)} bytes)")
