"""Entry point: start the refresh loop, then serve.

The first fetch runs immediately in the background thread; until it lands,
endpoints return 503 and /healthz reports no-snapshot. On every later start
the previous snapshot is on disk, so the map is served instantly.
"""

from __future__ import annotations

import logging

import uvicorn

from . import scheduler
from .web import app, settings


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    scheduler.start(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
