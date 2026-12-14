
import sys
from pathlib import Path

# Allow Python to import project modules from the parent folder
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server_threaded import ExamRequestHandler
from store import database_session


STUDENT_ID = "DURABLETEST"
QUESTION_ID = 1
CLIENT_SEQ = 100
REQUEST_ID = "threaded-durable-test-001"
ANSWER = "A"


def test_threaded_durable_ack():

    # Create a handler object without opening a real socket
    handler = ExamRequestHandler.__new__(ExamRequestHandler)

    # Simulate an authenticated student
    handler.student_id = STUDENT_ID

    # Prepare a SAVE request
    message = {
        "type": "SAVE",
        "question_id": QUESTION_ID,
        "client_seq": CLIENT_SEQ,
        "request_id": REQUEST_ID,
        "answer": ANSWER
    }

    # Call the actual threaded server SAVE method
    response = handler.save_answer(message)
    print("Threaded SAVE response:", response)
    assert response["type"] == "ACK"
    print("PASS: Threaded server returned SAVE ACK")

    # Open a completely fresh database connection
    with database_session() as connection:

        saved = connection.execute(
            """
            SELECT answer, client_seq
            FROM answers
            WHERE student_id = ? AND question_id = ?
            """,
            (STUDENT_ID, QUESTION_ID)
        ).fetchone()

        processed = connection.execute(
            """
            SELECT response_json
            FROM processed_requests
            WHERE student_id = ? AND request_id = ?
            """,
            (STUDENT_ID, REQUEST_ID)
        ).fetchone()

    assert saved is not None
    assert saved["answer"] == ANSWER
    assert saved["client_seq"] == CLIENT_SEQ
    print("PASS: Fresh connection can read saved answer")

    assert processed is not None
    print("PASS: Processed request is committed")

    assert response["sequence_number"] == CLIENT_SEQ
    print("PASS: ACK contains the correct sequence number")

    print("\nAll threaded durable ACK tests passed!")


if __name__ == "__main__":
    test_threaded_durable_ack()
