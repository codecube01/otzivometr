from app.limits import RateLimiter


def test_rate_limiter_window_slides():
    limiter = RateLimiter(limit=2, window_sec=60)
    assert limiter.allow("ip", now=0) and limiter.allow("ip", now=10)
    assert not limiter.allow("ip", now=20)
    assert limiter.allow("other", now=20)
    assert limiter.allow("ip", now=61)      # первый запрос выпал из окна
    assert not limiter.allow("ip", now=62)
