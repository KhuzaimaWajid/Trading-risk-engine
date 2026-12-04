from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from tre.api.deps import CurrentUser, ServicesDep, SessionDep
from tre.api.schemas.auth import Credentials, TokenOut, UserOut
from tre.auth.passwords import hash_password, verify_password
from tre.auth.tokens import create_token
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import users as users_repo
from tre.wiring import Services

router = APIRouter(prefix="/auth", tags=["auth"])


def _token(user_id: int, services: Services) -> TokenOut:
    settings = services.settings
    token, expires_in = create_token(
        user_id,
        secret=settings.jwt_secret.get_secret_value(),
        ttl_minutes=settings.jwt_ttl_minutes,
    )
    return TokenOut(access_token=token, expires_in=expires_in)


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(body: Credentials, services: ServicesDep, session: SessionDep) -> TokenOut:
    """Create a user and their first paper account (default challenge rules)."""
    taken = HTTPException(status.HTTP_409_CONFLICT, "this email is already registered")
    if await users_repo.get_by_email(session, body.email) is not None:
        raise taken
    password_hash = await asyncio.to_thread(hash_password, body.password)  # CPU-heavy
    settings = services.settings
    try:
        user = await users_repo.create(session, email=body.email, password_hash=password_hash)
        await accounts_repo.create(
            session,
            user_id=user.id,
            name="Challenge #1",
            starting_balance=settings.default_starting_balance,
            daily_loss_limit_pct=settings.default_daily_loss_pct,
            max_drawdown_pct=settings.default_max_drawdown_pct,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise taken from exc
    return _token(user.id, services)


@router.post("/login", response_model=TokenOut)
async def login(body: Credentials, services: ServicesDep, session: SessionDep) -> TokenOut:
    user = await users_repo.get_by_email(session, body.email)
    if user is None or not await asyncio.to_thread(
        verify_password, user.password_hash, body.password
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email or password")
    return _token(user.id, services)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
