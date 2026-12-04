from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from tre.api.deps import ServicesDep

log = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health")
async def health(services: ServicesDep, response: Response) -> dict[str, object]:
    db_ok = redis_ok = False
    try:
        async with services.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        log.exception("health: database check failed")
    try:
        redis_ok = bool(await services.redis.ping())
    except Exception:
        log.exception("health: redis check failed")
    if not (db_ok and redis_ok):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if db_ok and redis_ok else "degraded", "db": db_ok, "redis": redis_ok}
