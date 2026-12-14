import threading

from server_threaded import ExamTCPServer, connection_limiter


def test_connection_limit():

    # Temporarily use a limit of 2 connections
    original_maximum = connection_limiter.maximum
    original_active = connection_limiter.active_connections

    connection_limiter.maximum = 2
    connection_limiter.active_connections = 0

    server = ExamTCPServer(
        ("127.0.0.1", 0),
        lambda request, address: None
    )

    try:
        first = connection_limiter.acquire()
        second = connection_limiter.acquire()
        third = connection_limiter.acquire()

        assert first is True
        assert second is True
        assert third is False

        connection_limiter.release()

        fourth = connection_limiter.acquire()

        assert fourth is True

        connection_limiter.release()
        connection_limiter.release()

        assert connection_limiter.active_connections == 0

        print("PASS: Connection limit enforced")
        print("PASS: Released slots can be reused")
        print("PASS: Active connection count returns to zero")

    finally:
        server.server_close()

        connection_limiter.maximum = original_maximum
        connection_limiter.active_connections = original_active


if __name__ == "__main__":
    test_connection_limit()