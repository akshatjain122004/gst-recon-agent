import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import Ctx
from app.core.security import create_access_token, verify_password
from app.db.session import unscoped_session

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (OAuth2 token type, not a secret)


class MeOut(BaseModel):
    id: uuid.UUID
    firm_id: uuid.UUID
    email: str
    full_name: str
    role: str


@router.post("/login")
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> TokenOut:
    """Email + password (sent as the OAuth2 `username` field) -> JWT."""
    with unscoped_session() as db:
        row = (
            db.execute(
                text("SELECT id, firm_id, password_hash, is_active FROM auth_user_by_email(:e)"),
                {"e": form.username.strip()},
            )
            .mappings()
            .first()
        )
    password_hash = row["password_hash"] if row else None
    # Always verify (against a dummy hash if needed) so timing doesn't reveal valid emails.
    if not verify_password(form.password, password_hash) or not row or not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenOut(access_token=create_access_token(row["id"], row["firm_id"]))


@router.get("/me")
def me(ctx: Ctx) -> MeOut:
    u = ctx.user
    return MeOut(id=u.id, firm_id=u.firm_id, email=u.email, full_name=u.full_name, role=u.role)
