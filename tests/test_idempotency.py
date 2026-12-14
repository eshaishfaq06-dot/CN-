
import sys
from pathlib import Path
import uuid

# Allow imports from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server_async import AsyncExamClient
from store import database_session


def create_test_client(student_id):

    client = AsyncExamClient.__new__(AsyncExamClient)
    client.student_id = student_id

    return client


def test_duplicate_save():

    student_id = "SESSIONTEST"
    client = create_test_client(student_id)

    with database_session() as connection:
        existing = connection.execute("""
            SELECT client_seq
            FROM answers
            WHERE student_id = ? AND question_id = ?
        """, (student_id, 1)).fetchone()

        next_seq = existing["client_seq"] + 1 if existing else 1

    request_id = f"IDEMPOTENCY-TEST-{uuid.uuid4()}"

    message = {
        "type": "SAVE",
        "question_id": 1,
        "client_seq": next_seq,
        "answer": "B",
        "request_id": request_id
    }

    first_response = client.save_answer(message)

    assert first_response["type"] == "ACK"

    print("PASS: First SAVE request acknowledged")

    second_response = client.save_answer(message)

    assert second_response == first_response

    print("PASS: Duplicate SAVE returned original ACK")

    with database_session() as connection:

        answer = connection.execute("""
            SELECT client_seq, answer
            FROM answers
            WHERE student_id = ? AND question_id = ?
        """, (student_id, 1)).fetchone()

        records = connection.execute("""
            SELECT COUNT(*) AS total
            FROM processed_requests
            WHERE student_id = ? AND request_id = ?
        """, (student_id, request_id)).fetchone()

    assert answer["client_seq"] == next_seq
    assert answer["answer"] == "B"
    assert records["total"] == 1

    print("PASS: Answer stored correctly")
    print("PASS: Only one processed-request record exists")


def test_stale_sequence():

    student_id = "SESSIONTEST"
    client = create_test_client(student_id)

    # Seed the original answer for this independent test.
    with database_session() as connection:

        connection.execute("""
            INSERT INTO answers (
                student_id,
                question_id,
                client_seq,
                answer
            )
            VALUES (?, ?, ?, ?)
        """, (student_id, 1, 5, "B"))

    # Send the same sequence number again with a different answer.
    message = {
        "type": "SAVE",
        "question_id": 1,
        "client_seq": 5,
        "answer": "C",
        "request_id": f"STALE-TEST-{uuid.uuid4()}"
    }

    response = client.save_answer(message)

    assert response["type"] == "ERROR"
    assert "Stale or duplicate" in response["message"]

    print("PASS: Stale sequence rejected")

    with database_session() as connection:

        answer = connection.execute("""
            SELECT client_seq, answer
            FROM answers
            WHERE student_id = ? AND question_id = ?
        """, (student_id, 1)).fetchone()

    assert answer["client_seq"] == 5
    assert answer["answer"] == "B"

    print("PASS: Existing answer was not overwritten")


def test_duplicate_submit():

    student_id = "SESSIONTEST"
    client = create_test_client(student_id)

    request_id = f"SUBMIT-TEST-{uuid.uuid4()}"

    message = {
        "type": "SUBMIT",
        "request_id": request_id,
        "sequence_number": 10
    }

    # First submission request.
    first_response = client.submit_exam(message)

    assert first_response["type"] == "SUBMIT_ACK"

    print("PASS: First SUBMIT request acknowledged")

    # Repeat the same request.
    second_response = client.submit_exam(message)

    assert second_response == first_response

    print("PASS: Duplicate SUBMIT returned original ACK")

    # Verify only one submission exists.
    with database_session() as connection:

        submissions = connection.execute("""
            SELECT COUNT(*) AS total
            FROM submissions
            WHERE student_id = ?
        """, (student_id,)).fetchone()

        records = connection.execute("""
            SELECT COUNT(*) AS total
            FROM processed_requests
            WHERE student_id = ? AND request_id = ?
        """, (student_id, request_id)).fetchone()

    assert submissions["total"] == 1
    assert records["total"] == 1

    print("PASS: Only one submission record exists")
    print("PASS: Only one SUBMIT request record exists")


if __name__ == "__main__":

    test_duplicate_save()
    test_stale_sequence()
    test_duplicate_submit()

    print("\nAll idempotency tests passed.")
