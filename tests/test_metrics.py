
from metrics import ServerMetrics


def test_connections():
    metrics = ServerMetrics()

    metrics.connection_opened()
    metrics.connection_opened()

    assert metrics.snapshot()["active_connections"] == 2

    metrics.connection_closed()

    assert metrics.snapshot()["active_connections"] == 1

    print("PASS: Connection metrics")


def test_requests():
    metrics = ServerMetrics()

    metrics.request_started()
    metrics.request_completed(0.05, success=True)

    metrics.request_started()
    metrics.request_completed(0.10, success=False)

    data = metrics.snapshot()

    assert data["total_requests"] == 2
    assert data["successful_requests"] == 1
    assert data["failed_requests"] == 1

    print("PASS: Request metrics")


def test_errors():
    metrics = ServerMetrics()

    metrics.record_error()

    assert metrics.snapshot()["total_errors"] == 1

    print("PASS: Error metrics")


def test_latency():
    metrics = ServerMetrics()

    metrics.request_completed(0.05)
    metrics.request_completed(0.15)

    data = metrics.snapshot()

    assert data["average_latency_seconds"] == 0.1
    assert data["maximum_latency_seconds"] == 0.15

    print("PASS: Latency metrics")


def test_latency_percentiles():
    metrics = ServerMetrics()

    for latency in [0.001] * 94 + [0.002] * 4 + [0.004] * 2:
        metrics.request_completed(latency)

    data = metrics.snapshot()

    assert data["p95_latency_seconds"] == 0.002
    assert data["p99_latency_seconds"] == 0.004


def test_latency_percentiles_with_no_requests():
    data = ServerMetrics().snapshot()

    assert data["p95_latency_seconds"] == 0.0
    assert data["p99_latency_seconds"] == 0.0


def test_latency_percentiles_in_overflow_bucket():
    metrics = ServerMetrics()
    metrics.request_completed(40)

    data = metrics.snapshot()

    assert data["p95_latency_seconds"] is None
    assert data["p99_latency_seconds"] is None


if __name__ == "__main__":
    test_connections()
    test_requests()
    test_errors()
    test_latency()
