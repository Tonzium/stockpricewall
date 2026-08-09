"""Color mapping for daily % change.

Two palettes:

- "full": finviz-style diverging gradient, dark red -> neutral dark gray ->
  dark green, clamped to +-3%. Neutral midpoint is gray (never a hue), per
  standard diverging-palette practice.

- "acep7": flat bucketed colors for a 7-color ACeP e-paper panel (black,
  white, green, blue, red, yellow, orange). E-paper wants solid fills, no
  gradients or dithering. BUCKETS below is the single tuning point once the
  physical panel arrives.
"""

from __future__ import annotations

RGB = tuple[int, int, int]

# finviz-style anchors
FULL_RED: RGB = (246, 53, 56)      # -3% and below
FULL_MID: RGB = (65, 69, 84)       # 0% (neutral dark gray-blue)
FULL_GREEN: RGB = (48, 204, 90)    # +3% and above
FULL_BG: RGB = (38, 41, 49)        # canvas background
FULL_CLAMP = 3.0

# The 7 colors an ACeP panel can physically show.
ACEP = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "green": (0, 130, 60),
    "blue": (0, 70, 190),
    "red": (200, 30, 30),
    "yellow": (240, 200, 0),
    "orange": (240, 130, 30),
}

# (upper_bound_pct, fill, text) - first bucket whose bound exceeds pct wins.
# Tune these thresholds/colors against the real panel later.
BUCKETS: list[tuple[float, RGB, RGB]] = [
    (-2.0, ACEP["red"], ACEP["white"]),      # pct <= -2 : strong loss
    (-0.5, ACEP["orange"], ACEP["black"]),   # -2 < pct <= -0.5 : mild loss
    (0.5, ACEP["white"], ACEP["black"]),     # -0.5 < pct < +0.5 : flat
    (2.0, ACEP["yellow"], ACEP["black"]),    # +0.5 <= pct < +2 : mild gain
    (float("inf"), ACEP["green"], ACEP["white"]),  # pct >= +2 : strong gain
]


def _lerp(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def full_color(pct: float) -> RGB:
    t = max(-1.0, min(1.0, pct / FULL_CLAMP))
    if t < 0:
        return _lerp(FULL_MID, FULL_RED, -t)
    return _lerp(FULL_MID, FULL_GREEN, t)


def acep_color(pct: float) -> tuple[RGB, RGB]:
    """Return (fill, text) for the ACeP bucket containing pct."""
    for bound, fill, text in BUCKETS:
        if pct <= bound:
            return fill, text
    return BUCKETS[-1][1], BUCKETS[-1][2]


def to_hex(rgb: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)
