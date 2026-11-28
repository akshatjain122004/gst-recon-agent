import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Ctx
from app.core.gstin import gstin_problem
from app.db.models import Client

router = APIRouter(prefix="/clients", tags=["clients"])

_GSTIN_ERRORS = {
    "length": "GSTIN must be exactly 15 characters",
    "charset": "GSTIN may contain only letters and digits",
    "state": "GSTIN must start with a valid 2-digit state code",
    "pan": "Characters 3-12 of the GSTIN must be a PAN (5 letters, 4 digits, 1 letter)",
    "entity": "Character 13 of the GSTIN (entity number) cannot be 0",
    "checksum": "GSTIN check character is wrong: please re-check for a typo",
}


class ClientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    gstin: str
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("gstin")
    @classmethod
    def _valid_gstin(cls, value: str) -> str:
        value = value.strip().upper()
        problem = gstin_problem(value)
        if problem is not None:
            raise ValueError(_GSTIN_ERRORS[problem])
        return value


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    gstin: str
    state_code: str
    phone: str | None
    created_at: datetime


_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")


@router.get("")
def list_clients(ctx: Ctx) -> list[ClientOut]:
    rows = ctx.db.scalars(
        select(Client).where(Client.firm_id == ctx.firm_id).order_by(Client.name, Client.id)
    )
    return [ClientOut.model_validate(c) for c in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_client(body: ClientCreate, ctx: Ctx) -> ClientOut:
    client = Client(
        firm_id=ctx.firm_id,
        name=body.name.strip(),
        gstin=body.gstin,
        state_code=body.gstin[:2],
        phone=body.phone,
    )
    try:
        with ctx.db.begin_nested():
            ctx.db.add(client)
            ctx.db.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A client with this GSTIN already exists"
        ) from None
    ctx.db.refresh(client)
    return ClientOut.model_validate(client)


@router.get("/{client_id}")
def get_client(client_id: uuid.UUID, ctx: Ctx) -> ClientOut:
    # 404 (not 403) for another firm's client: don't confirm that the id exists.
    client = ctx.db.scalar(
        select(Client).where(Client.id == client_id, Client.firm_id == ctx.firm_id)
    )
    if client is None:
        raise _NOT_FOUND
    return ClientOut.model_validate(client)
