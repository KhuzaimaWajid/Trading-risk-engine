import json
from datetime import datetime

import pytest
from pydantic import ValidationError

from support import D, make_tick
from tre.domain.tick import Tick


def test_wire_format_round_trips() -> None:
    tick = make_tick(5, "97412.50000000", qty="0.01230000").model_copy(update={"received_ms": 99})
    wire = json.loads(json.dumps(tick.to_wire()))
    assert wire["type"] == "tick"
    assert wire["p"] == "97412.5"
    assert wire["q"] == "0.0123"
    assert Tick.from_wire(wire) == tick.model_copy(
        update={"price": D("97412.5"), "qty": D("0.0123")}
    )


def test_naive_timestamps_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Tick(
            symbol="BTCUSDT",
            trade_id=1,
            price=D("1"),
            qty=D("1"),
            ts=datetime(2026, 12, 3, 12, 0),  # noqa: DTZ001
            is_buyer_maker=False,
        )
