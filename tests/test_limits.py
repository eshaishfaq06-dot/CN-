
from limits import ConnectionLimiter, RequestLimiter, RateLimiter


def test_connection_limiter():
    limiter = ConnectionLimiter(maximum=2)

    assert limiter.acquire() is True
    assert limiter.acquire() is True
    assert limiter.acquire() is False

    limiter.release()

    assert limiter.acquire() is True

    print("PASS: Connection limiter")


def test_request_limiter():
    limiter = RequestLimiter(maximum=1)

    assert limiter.acquire() is True
    assert limiter.acquire() is False

    limiter.release()

    assert limiter.acquire() is True

    limiter.release()

    print("PASS: Request limiter")


def test_rate_limiter():
    limiter = RateLimiter(maximum=2)

    assert limiter.allow_request("student1") is True
    assert limiter.allow_request("student1") is True
    assert limiter.allow_request("student1") is False

    print("PASS: Rate limiter")


def test_rate_limiter_removes_stale_clients(monkeypatch):
    current_time = [0]
    monkeypatch.setattr("limits.time.monotonic", lambda: current_time[0])
    limiter = RateLimiter(maximum=2)

    assert limiter.allow_request("stale-client") is True
    current_time[0] = 59.5
    assert limiter.allow_request("active-client") is True
    assert "stale-client" in limiter.clients

    current_time[0] = 60
    assert limiter.allow_request("new-client") is True

    assert "stale-client" not in limiter.clients
    assert "active-client" in limiter.clients


if __name__ == "__main__":
    test_connection_limiter()
    test_request_limiter()
    test_rate_limiter()
