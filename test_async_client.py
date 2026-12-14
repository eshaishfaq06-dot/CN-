import socket

from protocol import encode_message, receive_message

HOST = "127.0.0.1"
PORT = 5001


def send_message(client, message):
    client.sendall(encode_message(message))
    return receive_message(client)


def test_async_get_paper():

    with socket.create_connection((HOST, PORT), timeout=5) as client:

        login_response = send_message(client, {
            "type": "LOGIN",
            "student_id": "ASYNCTEST",
            "password": "AsyncTest#2026"
        })

        print("Login response:", login_response["type"])

        assert login_response["type"] == "LOGIN_ACK"

        paper_response = send_message(client, {
            "type": "GET_PAPER"
        })

        print("\nGET_PAPER response:")
        print(paper_response)

        assert paper_response["type"] == "PAPER"
        assert isinstance(paper_response["questions"], list)
        assert isinstance(paper_response["questions"], list)

        print("\nPASS: Async TCP GET_PAPER test")


if __name__ == "__main__":
    test_async_get_paper()



