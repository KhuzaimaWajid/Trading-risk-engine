from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from tre.domain.errors import DomainError


async def _domain_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    body = {"error": exc.code, "message": exc.message, **exc.details}
    return JSONResponse(status_code=exc.status, content=jsonable_encoder(body))


def install_error_handlers(app: FastAPI) -> None:
    """Domain errors become JSON like {"error": "RISK_REJECTED", "message": "...", ...}."""
    app.add_exception_handler(DomainError, _domain_error)
