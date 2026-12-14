import socket

from protocol import encode_message, receive_message

HOST = "127.0.0.1"
PORT = 5001

with socket.create_connection((HOST, PORT)) as client:

    # Login
    login_request = {
        "type": "LOGIN",
        "student_id": "S103",
        "password": "AsyncSubmit#2026"
    }

    client.sendall(encode_message(login_request))
    login_response = receive_message(client)

    assert login_response["type"] == "LOGIN_ACK"
    token = login_response["token"]

    print("PASS: Login")

    # Try saving after submission
    save_request = {
        "type": "SAVE",
        "token": token,
        "question_id": 1,
        "client_seq": 1,
        "answer": "C",
        "request_id": "async-after-submit-001"
    }

    client.sendall(encode_message(save_request))
    response = receive_message(client)

    print("Post-submission SAVE response:", response)

    assert response["type"] == "ERROR"

    print("PASS: Async post-submission SAVE rejection")