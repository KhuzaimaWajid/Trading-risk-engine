import json

from support import D
from tre.clock import from_ms
from tre.domain.tick import Tick
from tre.marketdata.binance.messages import (
    StreamControl,
    parse_rest_trades,
    parse_stream_message,
)

COMBINED = json.dumps(
    {
        "stream": "btcusdt@aggTrade",
        "data": {
            "e": "aggTrade",
            "E": 1764787520123,
            "s": "BTCUSDT",
            "a": 3123456789,
            "p": "97412.50000000",
            "q": "0.01230000",
            "f": 5000,
            "l": 5003,
            "T": 1764787520120,
            "m": True,
            "M": True,
        },
    }
)


def test_parses_an_aggregate_trade() -> None:
    tick = parse_stream_message(COMBINED, received_ms=42)
    assert isinstance(tick, Tick)
    assert tick.symbol == "BTCUSDT"
    assert tick.trade_id == 3123456789
    assert tick.price == D("97412.5")
    assert tick.qty == D("0.0123")
    assert tick.ts == from_ms(1764787520120)
    assert tick.is_buyer_maker is True
    assert tick.received_ms == 42


def test_server_shutdown_means_reconnect() -> None:
    raw = json.dumps({"stream": "!serverShutdown", "data": {"e": "serverShutdown", "E": 1}})
    assert parse_stream_message(raw, 0) is StreamControl.SHUTDOWN


def test_other_messages_are_ignored() -> None:
    assert parse_stream_message(json.dumps({"result": None, "id": 1}), 0) is None


def test_parses_a_rest_page() -> None:
    raw = json.dumps(
        [{"a": 10, "p": "1.5", "q": "2", "f": 1, "l": 1, "T": 1764787520000, "m": False}]
    )
    ticks = parse_rest_trades(raw, "ethusdt", received_ms=7)
    assert [(t.symbol, t.trade_id, t.price) for t in ticks] == [("ETHUSDT", 10, D("1.5"))]
