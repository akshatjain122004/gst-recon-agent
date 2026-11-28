import logging

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import unscoped_session

router = APIRouter(tags=["health"])
log = logging.getLogger(__name__)


class HealthOut(BaseModel):
    status: str  # "ok" | "degraded"
    db: str  # "ok" | "unreachable"


@router.get("/health")
def health(response: Response) -> HealthOut:
    try:
        with unscoped_session() as db:
            db.execute(text("SELECT 1"))
        db_state = "ok"
    except SQLAlchemyError:
        log.warning("health: database unreachable", exc_info=True)
        db_state = "unreachable"
    if db_state != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(status="ok" if db_state == "ok" else "degraded", db=db_state)
