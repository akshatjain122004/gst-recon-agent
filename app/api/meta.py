"""Reference data the frontend needs (not client data, but still behind login)."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Ctx
from app.core.gstin import STATE_CODES

router = APIRouter(prefix="/meta", tags=["meta"])


class StateOut(BaseModel):
    code: str
    name: str


@router.get("/states")
def list_states(ctx: Ctx) -> list[StateOut]:
    return [StateOut(code=code, name=name) for code, name in sorted(STATE_CODES.items())]
