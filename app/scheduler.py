"""Background refresh loop, aware of US market hours.

Refresh every refresh_minutes_market during NYSE hours (Mon-Fri 9:30-16:00
America/New_York, ignoring holidays - an off-hours fetch is harmless), and
every refresh_minutes_offhours otherwise. Any failure keeps the last good
snapshot on disk; the web layer never notices.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
from zoneinfo import ZoneInfo

from .config import Settings
from .fetch import refresh_snapshot

log = logging.getLogger(__name__)
NYSE = ZoneInfo("America/New_York")


def market_is_open(now: dt.datetime | None = None) -> bool:
    now = (now or dt.datetime.now(tz=NYSE)).astimezone(NYSE)
    if now.weekday() >= 5:
        return False
    minutes = now.hour * 60 + now.minute
    return 9 * 60 + 30 <= minutes < 16 * 60


def start(settings: Settings) -> threading.Thread:
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                refresh_snapshot(settings)
            except Exception:
                log.exception("Snapshot refresh failed; keeping last good data")
            minutes = (settings.refresh_minutes_market if market_is_open()
                       else settings.refresh_minutes_offhours)
            stop.wait(minutes * 60)

    thread = threading.Thread(target=loop, name="refresh-loop", daemon=True)
    thread.stop_event = stop  # so tests/main can stop it cleanly
    thread.start()
    return thread
