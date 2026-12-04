"""WebSocket endpoint: /ws?token=<jwt>

Client -> server: {"op": "subscribe", "symbols": ["BTCUSDT"]}, {"op": "unsubscribe", ...},
                  {"op": "ping"}
Server -> client: {"type": "hello", ...}, {"type": "tick", ...}, {"type": "fill", ...},
                  {"type": "account", ...}, {"type": "pong"}
Without a token the client only gets prices; with one, also its accounts' events.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from tre.api.ws.hub import ClientConnection, PriceHub
from tre.auth.tokens import InvalidToken, decode_token
from tre.db.repositories import accounts as accounts_repo
from tre.wiring import Services

log = logging.getLogger(__name__)
router = APIRouter()


def _handle(client: ClientConnection, hub: PriceHub, message: dict[str, Any]) -> None:
    op = message.get("op")
    symbols = {str(s).upper() for s in message.get("symbols", [])} & set(hub.symbols)
    if op == "subscribe":
        client.symbols |= symbols
    elif op == "unsubscribe":
        client.symbols -= symbols
    elif op == "ping":
        client.offer_event(json.dumps({"type": "pong"}))


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str | None = None) -> None:
    services: Services = websocket.app.state.services
    hub: PriceHub = websocket.app.state.hub

    account_ids: set[int] = set()
    if token:
        try:
            user_id = decode_token(token, secret=services.settings.jwt_secret.get_secret_value())
        except InvalidToken:
            await websocket.close(code=1008)  # policy violation: bad token
            return
        async with services.sessions() as session:
            account_ids = set(await accounts_repo.ids_for_user(session, user_id))

    await websocket.accept()
    client = hub.register(websocket, account_ids)
    sender = asyncio.create_task(client.run_sender(), name="ws-sender")
    try:
        await websocket.send_text(
            json.dumps({"type": "hello", "symbols": hub.symbols, "accounts": sorted(account_ids)})
        )
        while not client.closed:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(message, dict):
                _handle(client, hub, message)
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("websocket error")
    finally:
        hub.unregister(client)
        sender.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await sender
