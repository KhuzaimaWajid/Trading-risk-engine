from tre.marketdata.backoff import Backoff


def test_delays_double_until_the_cap() -> None:
    backoff = Backoff(base=0.5, cap=8.0, rng=lambda: 1.0)  # rng=1 -> the full step
    assert [backoff.next_delay() for _ in range(6)] == [0.5, 1.0, 2.0, 4.0, 8.0, 8.0]


def test_jitter_stays_between_half_and_the_full_step() -> None:
    low = Backoff(base=1.0, cap=60.0, rng=lambda: 0.0)
    high = Backoff(base=1.0, cap=60.0, rng=lambda: 0.999)
    for attempt in range(8):
        step = min(60.0, 2.0**attempt)
        assert low.next_delay() == step / 2
        assert step / 2 <= high.next_delay() < step


def test_reset_starts_over() -> None:
    backoff = Backoff(base=1.0, rng=lambda: 1.0)
    backoff.next_delay()
    backoff.next_delay()
    backoff.reset()
    assert backoff.attempts == 0
    assert backoff.next_delay() == 1.0
