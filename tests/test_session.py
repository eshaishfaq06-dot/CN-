
from session import create_session, validate_session, resume_session
from store import database_session


def test_session_recovery():

    student_id = "SESSIONTEST"

    # 1. Create a session
    token = create_session(student_id)

    print("PASS: Session created")

    # 2. Validate the session
    result = validate_session(token)

    assert result == student_id

    print("PASS: Session token validated")

    # 3. Save an answer
    with database_session() as connection:
        connection.execute("""
            INSERT INTO answers (
                student_id,
                question_id,
                client_seq,
                answer
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(student_id, question_id)
            DO UPDATE SET
                client_seq = excluded.client_seq,
                answer = excluded.answer,
                updated_at = CURRENT_TIMESTAMP
        """, (student_id, 1, 1, "A"))

    print("PASS: Test answer saved")

    # 4. Recover the session
    recovered = resume_session(token)

    assert recovered is not None
    assert recovered["student_id"] == student_id
    assert len(recovered["answers"]) == 1
    assert recovered["answers"][0]["answer"] == "A"

    print("PASS: Saved answer recovered")

    # 5. Reject an invalid token
    assert validate_session("invalid-token") is None

    print("PASS: Invalid token rejected")


def test_session_expiry():

    student_id = "SESSIONTEST"

    # Create a short-lived session
    token = create_session(student_id, lifetime_minutes=1)

    print("PASS: Short-lived session created")

    # Manually expire it
    with database_session() as connection:
        connection.execute("""
            UPDATE sessions
            SET expires_at = '2000-01-01T00:00:00+00:00'
            WHERE student_id = ?
        """, (student_id,))

    # Check expired session
    assert validate_session(token) is None

    print("PASS: Expired session rejected")

    # Check recovery is rejected
    assert resume_session(token) is None

    print("PASS: Expired session cannot resume")


if __name__ == "__main__":
    test_session_recovery()
    test_session_expiry()

    print("\nAll session tests passed.")
