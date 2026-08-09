# Stock Price Wall

A self-hosted, finviz-style market heatmap (https://finviz.com/map): a treemap
of US stocks where tile area = market cap, color = daily % change, grouped by
sector. Serves a browser view and a pre-rendered PNG for a 7-color ACeP
e-paper display.

- **Universe**: S&P 500 constituents (scraped from Wikipedia weekly, cached) —
  ~80% of US market cap; smaller stocks would be invisible at treemap scale.
  Duplicate share classes (GOOGL/GOOG, FOXA/FOX, NWSA/NWS) are deduplicated so
  a company's tile isn't double-counted. Add tickers outside the index (ADRs,
  fresh IPOs like SPCX) via `extra_tickers` — they're placed in their real
  sector using Yahoo's classification.
- **Grouping**: stocks group by GICS sector; sectors listed in `split_sectors`
  (default: Information Technology) are shown as their sub-industries instead —
  Semiconductors, Software Infra, Tech Hardware, ... — finviz-style.
  Sub-industries below 2% of the sector merge into an "Other" group
  (thresholds and display names at the top of `app/treemap.py`).
- **Data**: yfinance (free, no API key). Prices refresh every 15 min during
  market hours; market caps once a day. The last good snapshot is always kept,
  so a Yahoo outage never blanks the display.

## Endpoints

| URL | What |
|---|---|
| `/` | browser view (SVG, finviz gradient, hover tooltips, auto-refresh) |
| `/map.png?w=800&h=640&palette=acep7` | flat 7-color PNG for e-paper |
| `/map.png?w=1600&h=900&palette=full` | gradient PNG |
| `/api/snapshot.json` | raw data |
| `/healthz` | snapshot age / staleness |

## Run locally

Managed with [uv](https://docs.astral.sh/uv/) — `pyproject.toml` + `uv.lock`.

```sh
uv sync                        # creates .venv with pinned deps
uv run python -m app.main      # first fetch takes a few minutes
# open http://localhost:8000/
```

Standalone steps for debugging:

```sh
uv run python -m app.universe     # scrape + cache the S&P 500 list
uv run python -m app.fetch        # fetch prices/caps, write data/snapshot.json
uv run python -m app.render_png   # render data/map_full.png + data/map_acep7.png
```

## Deploy

See `deploy/INSTALL.md` for the Proxmox Debian LXC + systemd setup.

## Layout of the code

```
app/universe.py    S&P 500 list (Wikipedia, cached weekly) + extra-ticker
                   lookups, share-class dedup, Yahoo->GICS name mapping
app/fetch.py       yfinance prices + market caps -> data/snapshot.json
app/treemap.py     pure squarified-treemap geometry (shared by SVG and PNG),
                   sector-into-industries splitting
app/colors.py      gradient + ACeP bucket palette (tune BUCKETS here)
app/render_png.py  Pillow renderer
app/web.py         FastAPI endpoints
app/scheduler.py   market-hours-aware refresh loop
```

## Configuration

Via `config.toml` in the project root (gitignored, see keys in
`app/config.py`) or `STOCKWALL_*` environment variables. Example:

```toml
extra_tickers = ["SPCX", "ASML", "NOK"]
split_sectors = ["Information Technology"]
```
