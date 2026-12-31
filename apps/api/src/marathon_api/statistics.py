"""P6-065: adds one to a daily total. Never who, never when exactly."""

import logging
import time
from threading import Lock
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.database import Database

log = logging.getLogger("marathon.statistics")

Metric = Literal["visit", "event_page", "sign_in", "gallery"]
Source = Literal["instagram", "google", "facebook", "other", "unknown"]

# Phone networks put many runners behind one address, so the per-address limit is generous.
# It only keeps one machine from filling the totals.
SOURCE_COUNTS_PER_HOUR = 600
TOTAL_COUNTS_PER_HOUR = 30_000


class CountLimiter:
    """Caps the public count route. Kept in this process's memory only, and dropped with the
    first count of the next hour, so no visitor's address is ever stored."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._hour = 0
        self._total = 0
        self._sources: dict[str, int] = {}

    def allow(self, source: str) -> bool:
        hour = int(time.time() // 3600)
        with self._lock:
            if hour != self._hour:
                self._hour, self._total, self._sources = hour, 0, {}
            used = self._sources.get(source, 0)
            if used >= SOURCE_COUNTS_PER_HOUR or self._total >= TOTAL_COUNTS_PER_HOUR:
                return False
            self._sources[source] = used + 1
            self._total += 1
            return True


def count(db: Database, metric: Metric, event_id: UUID | None, source: Source | None) -> None:
    """Best effort: a total that could not be written never fails what the visitor is doing."""
    try:
        with Session(db.app) as session, session.begin():
            # All of a day's visits from one source share a row. If it is stuck, give up soon:
            # a statistic must never hold the connections that sign-in needs.
            session.execute(
                text(
                    "SELECT pg_catalog.set_config('lock_timeout','500ms',true),"
                    " pg_catalog.set_config('statement_timeout','1000ms',true)"
                )
            )
            session.execute(
                text("SELECT marathon.count_statistic(:m, :e, :s)"),
                {"m": metric, "e": event_id, "s": source},
            )
    except Exception:  # noqa: BLE001 - the totals are not worth an error; no detail is logged
        log.warning("a daily total was not counted")
