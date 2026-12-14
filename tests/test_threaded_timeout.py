import socket

from server_threaded import receive_threaded_message


def test_idle_timeout():
    server_socket, client_socket = socket.socketpair()

    try:
        # Temporarily reduce idle timeout for this test
        from unittest.mock import patch

        with patch("server_threaded.IDLE_TIMEOUT", 1):
            try:
                receive_threaded_message(server_socket)

                print("FAIL: Expected idle timeout")

            except socket.timeout:
                print("PASS: Idle timeout works")

    finally:
        server_socket.close()
        client_socket.close()
def test_read_timeout():
    server_socket, client_socket = socket.socketpair()

    try:
        from unittest.mock import patch

        with patch("server_threaded.READ_TIMEOUT", 1):
            # Send only the first byte of the message header
            client_socket.sendall(b"\x00")

            try:
                receive_threaded_message(server_socket)

                print("FAIL: Expected read timeout")

            except socket.timeout:
                print("PASS: Read timeout works")

    finally:
        server_socket.close()
        client_socket.close()

if __name__ == "__main__":
    test_idle_timeout()
    test_read_timeout()