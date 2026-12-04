"""Domain errors. The API maps each one to an HTTP status and a stable error code."""

from __future__ import annotations

from typing import ClassVar


class DomainError(Exception):
    code: ClassVar[str] = "DOMAIN_ERROR"
    status: ClassVar[int] = 400

    def __init__(self, message: str, **details: object) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class InvalidOrder(DomainError):
    code = "INVALID_ORDER"
    status = 422


class UnknownSymbol(InvalidOrder):
    code = "UNKNOWN_SYMBOL"


class NoPrice(DomainError):
    code = "NO_PRICE"
    status = 503


class StalePrice(DomainError):
    code = "STALE_PRICE"
    status = 503


class AccountNotFound(DomainError):
    code = "ACCOUNT_NOT_FOUND"
    status = 404


class AccountNotActive(DomainError):
    code = "ACCOUNT_LOCKED"
    status = 409


class RiskRejected(DomainError):
    code = "RISK_REJECTED"
    status = 422


class PositionNotFound(DomainError):
    code = "POSITION_NOT_FOUND"
    status = 404


class PositionAlreadyClosed(DomainError):
    code = "POSITION_CLOSED"
    status = 409
