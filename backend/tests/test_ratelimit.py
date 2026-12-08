from app.ratelimit import DAY, MINUTE, RateLimiter


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_per_minute_window_slides():
    clock = Clock()
    rl = RateLimiter(per_minute=2, per_day=0, global_per_day=0, clock=clock)
    assert rl.check("a").allowed and rl.check("a").allowed
    d = rl.check("a")
    assert not d.allowed and d.reason == "minute" and 1 <= d.retry_after_s <= 60
    assert rl.check("b").allowed  # other clients are unaffected
    clock.t += MINUTE + 1
    assert rl.check("a").allowed


def test_per_day_limit():
    clock = Clock()
    rl = RateLimiter(per_minute=0, per_day=3, global_per_day=0, clock=clock)
    for _ in range(3):
        assert rl.check("a").allowed
        clock.t += MINUTE
    d = rl.check("a")
    assert not d.allowed and d.reason == "day"
    clock.t += DAY
    assert rl.check("a").allowed


def test_global_cap_across_clients():
    rl = RateLimiter(per_minute=0, per_day=0, global_per_day=2, clock=Clock())
    assert rl.check("a").allowed and rl.check("b").allowed
    d = rl.check("c")
    assert not d.allowed and d.reason == "global"


def test_rejected_requests_are_not_counted():
    clock = Clock()
    rl = RateLimiter(per_minute=1, per_day=2, global_per_day=0, clock=clock)
    assert rl.check("a").allowed
    for _ in range(5):
        assert not rl.check("a").allowed  # hammering while limited doesn't burn the daily allowance
    clock.t += MINUTE + 1
    assert rl.check("a").allowed


def test_zero_disables_all_limits():
    rl = RateLimiter(0, 0, 0, clock=Clock())
    assert all(rl.check("a").allowed for _ in range(100))
