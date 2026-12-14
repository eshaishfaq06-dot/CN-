
import json
import socket
import threading
import pytest

from protocol import encode_message, receive_message


def test_message_transfer():
    sender, receiver = socket.socketpair()

    message = {
        "type": "LOGIN",
        "student_id": "S101"
    }

    def send_data():
        sender.sendall(encode_message(message))
        sender.close()

    thread = threading.Thread(target=send_data)
    thread.start()

    received = receive_message(receiver)

    assert received == message

    receiver.close()
    thread.join()

    print("PASS: Message encoding and decoding")


def test_fragmented_message_and_connection_closure():
    sender, receiver = socket.socketpair()

    frame = encode_message({"type": "SAVE", "answer": "fragmented"})

    def send_fragments():
        sender.sendall(frame[:3])
        sender.sendall(frame[3:7])
        sender.sendall(frame[7:])
        sender.close()

    thread = threading.Thread(target=send_fragments)
    thread.start()

    assert receive_message(receiver) == {
        "type": "SAVE",
        "answer": "fragmented"
    }

    receiver.close()
    thread.join()

    sender, receiver = socket.socketpair()
    sender.close()

    with pytest.raises(ConnectionError, match="disconnected"):
        receive_message(receiver)

    receiver.close()


def test_invalid_message_length_rejected():
    sender, receiver = socket.socketpair()
    sender.sendall((1048577).to_bytes(4, "big"))

    with pytest.raises(ValueError, match="Invalid message length"):
        receive_message(receiver)

    sender.close()
    receiver.close()


def test_connection_closure_during_header_and_body():
    incomplete_frames = (
        b"\x00\x00",
        b"\x00\x00\x00\x05ab"
    )

    for incomplete_frame in incomplete_frames:
        sender, receiver = socket.socketpair()
        sender.sendall(incomplete_frame)
        sender.close()

        with pytest.raises(ConnectionError, match="disconnected"):
            receive_message(receiver)

        receiver.close()


def test_invalid_json_payload_rejected():
    sender, receiver = socket.socketpair()
    payload = b"{invalid"
    sender.sendall(len(payload).to_bytes(4, "big") + payload)
    sender.close()

    with pytest.raises(json.JSONDecodeError):
        receive_message(receiver)

    receiver.close()


if __name__ == "__main__":
    test_message_transfer()
