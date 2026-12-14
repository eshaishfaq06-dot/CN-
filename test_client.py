
import socket

from protocol import encode_message, receive_message

HOST = "127.0.0.1"
PORT = 5000


def send_message(client, message):
    client.sendall(encode_message(message))
    return receive_message(client)


def test_stale_save():

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        client.connect((HOST, PORT))

        login_response = send_message(client, {
            "type": "LOGIN",
            "student_id": "STALETEST",
            "password": "StaleTest#2026"
        })

        print("Login:", login_response["type"])

        # Newer answer: sequence number 5
        new_response = send_message(client, {
            "type": "SAVE",
            "question_id": 1,
            "client_seq": 5,
            "answer": "A",
            "request_id": "stale-test-new-001"
        })

        print("\nNewer request:")
        print(new_response)

        # Older answer: sequence number 4
        old_response = send_message(client, {
            "type": "SAVE",
            "question_id": 1,
            "client_seq": 4,
            "answer": "D",
            "request_id": "stale-test-old-001"
        })

        print("\nOlder request:")
        print(old_response)

        assert new_response["type"] == "ACK"
        assert old_response["type"] == "ERROR"

        print("\nPASS: Stale SAVE protection")

    finally:
        client.close()


if __name__ == "__main__":
    test_stale_save()
