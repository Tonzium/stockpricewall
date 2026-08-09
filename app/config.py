"""Settings for the stock price wall service.

Values come from (in order of precedence): environment variables prefixed
with STOCKWALL_, an optional config.toml next to the project root, then
the defaults below.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    data_dir: Path = PROJECT_ROOT / "data"
    host: str = "0.0.0.0"
    port: int = 8000

    # Refresh cadence
    refresh_minutes_market: int = 15    # during US market hours
    refresh_minutes_offhours: int = 60
    universe_max_age_days: int = 7
    marketcap_max_age_hours: int = 24

    # Rendering defaults (overridable per request via query params)
    default_width: int = 800
    default_height: int = 640

    # Extra tickers not in the S&P 500; placed in their real Yahoo sector
    extra_tickers: list[str] = field(default_factory=list)

    # Sectors shown split into their GICS sub-industries (finviz-style)
    split_sectors: list[str] = field(default_factory=lambda: ["Information Technology"])

    @property
    def universe_path(self) -> Path:
        return self.data_dir / "universe.json"

    @property
    def snapshot_path(self) -> Path:
        return self.data_dir / "snapshot.json"

    @property
    def marketcaps_path(self) -> Path:
        return self.data_dir / "marketcaps.json"


def load_settings() -> Settings:
    s = Settings()

    toml_path = PROJECT_ROOT / "config.toml"
    if toml_path.exists():
        with open(toml_path, "rb") as f:
            data = tomllib.load(f)
        for key, value in data.items():
            if hasattr(s, key):
                if key == "data_dir":
                    value = Path(value)
                setattr(s, key, value)

    for key in vars(s):
        env = os.environ.get(f"STOCKWALL_{key.upper()}")
        if env is None:
            continue
        current = getattr(s, key)
        if isinstance(current, bool):
            setattr(s, key, env.lower() in ("1", "true", "yes"))
        elif isinstance(current, int):
            setattr(s, key, int(env))
        elif isinstance(current, Path):
            setattr(s, key, Path(env))
        elif isinstance(current, list):
            items = [t.strip() for t in env.split(",") if t.strip()]
            if key == "extra_tickers":
                items = [t.upper() for t in items]
            setattr(s, key, items)
        else:
            setattr(s, key, env)

    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s
