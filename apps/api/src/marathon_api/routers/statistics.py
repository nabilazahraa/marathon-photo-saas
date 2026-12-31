"""P6-065: the website reports a visit, an opened event page or an opened gallery.

Public and without sign-in. The answer is always 204, so it tells a caller nothing: not
whether an event exists, and not whether the total was counted. Sign-ins are counted by the
sign-in route itself and orders are read from the orders, never from here.
"""

from fastapi import APIRouter, Request

from marathon_api.deps import ContextDep
from marathon_api.routers.participant import SourceDep, require_origin
from marathon_api.schemas_statistics import StatisticsCountRequest
from marathon_api.statistics import count

router = APIRouter(prefix="/v1/statistics")


@router.post("/counts", status_code=204)
def add_count(
    body: StatisticsCountRequest, request: Request, context: ContextDep, source: SourceDep
) -> None:
    require_origin(request, context)
    if context.count_limiter.allow(source):
        count(context.db, body.kind, body.event_id, body.source)
