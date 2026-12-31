"""P6-065 payloads: daily totals only."""

from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import model_validator

from marathon_api.schemas import RequestModel, ResponseModel
from marathon_api.statistics import Source


class StatisticsCountRequest(RequestModel):
    kind: Literal["visit", "event_page", "gallery"]
    event_id: UUID | None = None
    source: Source | None = None

    @model_validator(mode="after")
    def matches_kind(self) -> Self:
        if (self.kind == "visit") != (self.event_id is None):
            raise ValueError("eventId belongs to event_page and gallery only")
        if (self.kind == "gallery") != (self.source is None):
            raise ValueError("source belongs to visit and event_page only")
        return self


class StatisticsDay(ResponseModel):
    day: date
    visits: int


class StatisticsSources(ResponseModel):
    unknown: int = 0
    instagram: int = 0
    google: int = 0
    facebook: int = 0
    other: int = 0


class StatisticsEvent(ResponseModel):
    id: UUID
    name: str
    starts_at: datetime | None
    timezone_name: str
    visits: int
    sign_ins: int
    galleries: int
    orders_paid: int


class StatisticsChoice(ResponseModel):
    id: UUID
    name: str


class AdminStatistics(ResponseModel):
    counting_since: date | None
    first_day: date | None
    last_day: date
    visits: int
    event_pages: int
    sign_ins: int
    galleries: int
    orders_started: int
    orders_paid: int
    days: list[StatisticsDay]
    sources: StatisticsSources
    events: list[StatisticsEvent]
    choices: list[StatisticsChoice]
