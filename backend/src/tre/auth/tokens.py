from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"


class InvalidToken(Exception):
    pass


def create_token(
    user_id: int, *, secret: str, ttl_minutes: int, now: datetime | None = None
) -> tuple[str, int]:
    """Returns (token, lifetime in seconds)."""
    issued = now or datetime.now(UTC)
    expires = issued + timedelta(minutes=ttl_minutes)
    payload = {"sub": str(user_id), "iat": int(issued.timestamp()), "exp": int(expires.timestamp())}
    return jwt.encode(payload, secret, algorithm=ALGORITHM), ttl_minutes * 60


def decode_token(token: str, *, secret: str) -> int:
    """Returns the user id, or raises InvalidToken."""
    try:
        payload = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError as exc:
        raise InvalidToken(str(exc)) from exc
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.isdigit():
        raise InvalidToken("bad subject")
    return int(subject)
