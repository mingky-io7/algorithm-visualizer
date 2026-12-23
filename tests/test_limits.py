from datetime import datetime

import pytest

from limits import KST, LimitExceeded, Limiter


class Clock:
    now = datetime(2026, 12, 23, 23, 58, tzinfo=KST).timestamp()

    def __call__(self):
        return self.now


def test_per_minute_limit_and_recovery():
    clock = Clock()
    limiter = Limiter(clock=clock)
    for _ in range(5):
        limiter.use("a")
    with pytest.raises(LimitExceeded, match="1분에 5번"):
        limiter.use("a")
    limiter.use("b")
    clock.now += 60
    limiter.use("a")


def test_daily_limit_resets_at_korean_midnight():
    clock = Clock()
    limiter = Limiter(clock=clock)
    for i in range(200):
        limiter.use(f"visitor{i}")
    with pytest.raises(LimitExceeded, match="오늘"):
        limiter.use("new")
    clock.now += 90  # 23:59:30
    with pytest.raises(LimitExceeded):
        limiter.use("new")
    clock.now += 60  # 00:00:30
    limiter.use("new")


def test_old_visitors_are_forgotten():
    clock = Clock()
    limiter = Limiter(clock=clock)
    limiter.use("a")
    clock.now += 61
    limiter.use("b")
    assert list(limiter.recent) == ["b"]
