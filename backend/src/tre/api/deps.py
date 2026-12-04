from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from tre.auth.tokens import InvalidToken, decode_token
from tre.db.models import Account, User
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import users as users_repo
from tre.wiring import Services


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


async def get_session(services: ServicesDep) -> AsyncIterator[AsyncSession]:
    async with services.sessions() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    services: ServicesDep,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="not signed in",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    secret = services.settings.jwt_secret.get_secret_value()
    try:
        user_id = decode_token(credentials.credentials, secret=secret)
    except InvalidToken as exc:
        raise unauthorized from exc
    user = await users_repo.get(session, user_id)
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_owned_account(account_id: int, user: CurrentUser, session: SessionDep) -> Account:
    account = await accounts_repo.get_for_user(session, account_id, user.id)
    if account is None:  # 404, not 403: do not reveal that someone else's account exists
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="account not found")
    return account


OwnedAccount = Annotated[Account, Depends(get_owned_account)]
