from tre.marketdata.sequencer import Sequencer, Verdict


def test_first_trade_is_new() -> None:
    assert Sequencer().check("BTCUSDT", 100).verdict is Verdict.NEW


def test_next_id_is_new_and_repeats_are_duplicates() -> None:
    seq = Sequencer()
    seq.mark("BTCUSDT", 100)
    assert seq.check("BTCUSDT", 101).verdict is Verdict.NEW
    assert seq.check("BTCUSDT", 100).verdict is Verdict.DUPLICATE
    assert seq.check("BTCUSDT", 42).verdict is Verdict.DUPLICATE


def test_gap_reports_the_missing_range() -> None:
    seq = Sequencer()
    seq.mark("BTCUSDT", 100)
    check = seq.check("BTCUSDT", 105)
    assert check.verdict is Verdict.GAP
    assert (check.missing_from, check.missing_to, check.missing_count) == (101, 104, 4)


def test_symbols_are_tracked_separately() -> None:
    seq = Sequencer()
    seq.mark("BTCUSDT", 100)
    assert seq.check("ETHUSDT", 5).verdict is Verdict.NEW


def test_seed_from_the_database() -> None:
    seq = Sequencer()
    seq.seed("BTCUSDT", 999)
    assert seq.check("BTCUSDT", 1000).verdict is Verdict.NEW
    assert seq.check("BTCUSDT", 999).verdict is Verdict.DUPLICATE


def test_mark_never_moves_backwards() -> None:
    seq = Sequencer()
    seq.mark("BTCUSDT", 10)
    seq.mark("BTCUSDT", 5)
    assert seq.last_id("BTCUSDT") == 10
