
import json
import struct


# Maximum message size: 1 MB
MAX_MESSAGE_SIZE = 1024 * 1024


def encode_message(message):
    """
    Convert a Python dictionary into a TCP message.

    Format:
    4 bytes = message length
    Remaining bytes = JSON message
    """

    json_data = json.dumps(message).encode("utf-8")

    if len(json_data) > MAX_MESSAGE_SIZE:
        raise ValueError("Message is too large")

    # Store message length in 4 bytes
    header = struct.pack("!I", len(json_data))

    return header + json_data


def receive_message(sock):
    """
    Receive one complete message from a TCP socket.
    Handles partial TCP reads.
    """

    header = receive_exactly(sock, 4)

    message_length = struct.unpack("!I", header)[0]

    if message_length == 0 or message_length > MAX_MESSAGE_SIZE:
        raise ValueError("Invalid message length")

    message_data = receive_exactly(sock, message_length)

    return json.loads(message_data.decode("utf-8"))


def receive_exactly(sock, size):
    """
    Receive exactly the requested number of bytes.
    """

    data = bytearray()

    while len(data) < size:
        chunk = sock.recv(size - len(data))

        if not chunk:
            raise ConnectionError("Client disconnected")

        data.extend(chunk)

    return bytes(data)