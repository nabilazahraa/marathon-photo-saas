from fastapi import APIRouter
from sqlalchemy.exc import SQLAlchemyError

from marathon_api.deps import ContextDep
from marathon_api.errors import unavailable

router = APIRouter()


@router.get("/health/live")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
def ready(context: ContextDep) -> dict[str, str]:
    try:
        context.db.verify()
    except (SQLAlchemyError, RuntimeError):
        raise unavailable() from None
    return {"status": "ready"}
