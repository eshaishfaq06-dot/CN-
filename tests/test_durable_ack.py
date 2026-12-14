
import sys
from pathlib import Path
import uuid

# Allow imports from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server_async import AsyncExamClient
from store import database_session


def test_ack_after_commit():

    student_id = "DURABLETEST"

    # Create a client without opening a network connection.
    client = AsyncExamClient.__new__(AsyncExamClient)
    client.student_id = student_id

    request_id = f"DURABLE-TEST-{uuid.uuid4()}"

    # Get the next sequence number for question 1.
    with database_session() as connection:

        existing = connection.execute("""
            SELECT client_seq
            FROM answers
            WHERE student_id = ? AND question_id = ?
        """, (student_id, 1)).fetchone()

        next_seq = existing["client_seq"] + 1 if existing else 1

    message = {
        "type": "SAVE",
        "question_id": 1,
        "client_seq": next_seq,
        "answer": "A",
        "request_id": request_id
    }

    # Send SAVE request.
    response = client.save_answer(message)

    assert response["type"] == "ACK"

    print("PASS: Server returned SAVE ACK")

    # Open a fresh database connection after receiving ACK.
    with database_session() as connection:

        saved_answer = connection.execute("""
            SELECT client_seq, answer
            FROM answers
            WHERE student_id = ? AND question_id = ?
        """, (student_id, 1)).fetchone()

        saved_request = connection.execute("""
            SELECT request_id
            FROM processed_requests
            WHERE student_id = ? AND request_id = ?
        """, (student_id, request_id)).fetchone()

    assert saved_answer is not None
    assert saved_answer["client_seq"] == next_seq
    assert saved_answer["answer"] == "A"

    print("PASS: Fresh connection can read saved answer")

    assert saved_request is not None

    print("PASS: Processed request is committed")

    print("PASS: ACK returned after successful commit")


if __name__ == "__main__":

    test_ack_after_commit()

    print("\nAll durable ACK tests passed.")
