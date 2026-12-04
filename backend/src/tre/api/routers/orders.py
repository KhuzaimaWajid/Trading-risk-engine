from __future__ import annotations

from fastapi import APIRouter, Response, status

from tre.api.deps import OwnedAccount, ServicesDep
from tre.api.schemas.orders import CloseIn, OpenOrderIn, OrderResultOut
from tre.domain.enums import CloseReason
from tre.domain.orders import OpenOrder

router = APIRouter(prefix="/accounts/{account_id}", tags=["orders"])


@router.post(
    "/orders",
    response_model=OrderResultOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "Repeated client_order_id: the original result, nothing new"},
        422: {"description": "Invalid order, or rejected by a risk rule (error RISK_REJECTED)"},
        409: {"description": "Account locked by a risk rule"},
        503: {"description": "No fresh price for the symbol"},
    },
)
async def place_order(
    body: OpenOrderIn, account: OwnedAccount, services: ServicesDep, response: Response
) -> OrderResultOut:
    """Open a position with a market order. The stop-loss is required: its distance
    times the quantity is the risk the engine reserves before filling."""
    outcome = await services.orders.open_position(
        account.id,
        OpenOrder(
            symbol=body.symbol,
            side=body.side,
            qty=body.qty,
            stop_price=body.stop_price,
            client_order_id=body.client_order_id,
        ),
    )
    if outcome.duplicate:
        response.status_code = status.HTTP_200_OK
    return OrderResultOut.build(outcome.order, outcome.fill, outcome.position, outcome.duplicate)


@router.post("/positions/{position_id}/close", response_model=OrderResultOut)
async def close_position(
    position_id: int, body: CloseIn, account: OwnedAccount, services: ServicesDep
) -> OrderResultOut:
    outcome = await services.orders.close_position(
        account.id, position_id, client_order_id=body.client_order_id, reason=CloseReason.MANUAL
    )
    return OrderResultOut.build(outcome.order, outcome.fill, outcome.position, outcome.duplicate)
