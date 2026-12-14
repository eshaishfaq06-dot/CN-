
import asyncio
import pytest

from server_async import handle_client, connection_limiter
from server_async import receive_message
from unittest.mock import patch


@pytest.mark.asyncio
async def test_async_client_read_timeout():
    reader = asyncio.StreamReader()

    with patch("server_async.IDLE_TIMEOUT", 0.01):
        try:
            await receive_message(reader)
        except asyncio.TimeoutError:
            pass
        else:
            raise AssertionError("Async client read did not time out")


@pytest.mark.asyncio
async def test_async_connection_limit():

    original_maximum = connection_limiter.maximum

    connection_limiter.maximum = 2
    connection_limiter.active_connections = 0

    server = await asyncio.start_server(
        handle_client,
        "127.0.0.1",
        0
    )

    clients = []

    try:
        host, port = server.sockets[0].getsockname()[:2]

        # Connect the first two clients
        for _ in range(2):
            reader, writer = await asyncio.open_connection(
                host, port
            )
            clients.append((reader, writer))

        # Wait until both connections occupy slots
        deadline = asyncio.get_running_loop().time() + 3

        while connection_limiter.active_connections < 2:

            if asyncio.get_running_loop().time() > deadline:
                raise AssertionError(
                    "Server did not accept two connections"
                )

            await asyncio.sleep(0.01)

        assert connection_limiter.active_connections == 2

        # Attempt a third connection
        reader, writer = await asyncio.open_connection(
            host, port
        )

        try:
            data = await asyncio.wait_for(
                reader.read(1),
                timeout=2
            )

            assert data == b"", (
                "Third connection was not rejected"
            )

        finally:
            writer.close()
            await writer.wait_closed()

        print("PASS: First two TCP connections accepted")
        print("PASS: Third TCP connection rejected")

    finally:
        # Close the first two clients
        for reader, writer in clients:
            writer.close()

        await asyncio.gather(
            *(writer.wait_closed() for reader, writer in clients),
            return_exceptions=True
        )

        # Stop accepting new connections
        server.close()
        await server.wait_closed()

        # Wait for connection slots to be released
        deadline = asyncio.get_running_loop().time() + 3

        while connection_limiter.active_connections != 0:

            if asyncio.get_running_loop().time() > deadline:
                raise AssertionError(
                    "Connection slots were not released"
                )

            await asyncio.sleep(0.01)

        connection_limiter.maximum = original_maximum

    print("PASS: All connection slots released")


if __name__ == "__main__":
    asyncio.run(test_async_connection_limit())
