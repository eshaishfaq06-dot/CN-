
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from store import database_session


def hash_token(token):
    """Convert a session token into a SHA-256 hash."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(student_id, lifetime_minutes=120):
    """
    Create a new session for an existing student.

    Returns the original token to the client.
    Only its hash is stored in the database.
    """

    if lifetime_minutes <= 0:
        raise ValueError("Session lifetime must be positive")

    token = secrets.token_urlsafe(32)
    token_hash = hash_token(token)

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=lifetime_minutes)
    ).isoformat(timespec="seconds")

    with database_session() as connection:

        student = connection.execute(
            "SELECT student_id FROM students WHERE student_id = ?",
            (student_id,)
        ).fetchone()

        if student is None:
            raise ValueError("Student does not exist")

        # One active session per student.
        connection.execute("""
            INSERT INTO sessions (
                student_id,
                token_hash,
                expires_at
            )
            VALUES (?, ?, ?)

            ON CONFLICT(student_id)
            DO UPDATE SET
                token_hash = excluded.token_hash,
                created_at = CURRENT_TIMESTAMP,
                last_seen = CURRENT_TIMESTAMP,
                expires_at = excluded.expires_at
        """, (student_id, token_hash, expires_at))

    return token


def validate_session(token):
    """
    Check whether a session token is valid and not expired.

    Returns the student ID if valid; otherwise returns None.
    """

    if not isinstance(token, str) or not token:
        return None

    token_hash = hash_token(token)

    with database_session() as connection:

        session = connection.execute("""
            SELECT student_id, expires_at
            FROM sessions
            WHERE token_hash = ?
        """, (token_hash,)).fetchone()

        if session is None:
            return None

        expiry = datetime.fromisoformat(session["expires_at"])

        if datetime.now(timezone.utc) >= expiry:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?",
                (token_hash,)
            )
            return None

        connection.execute("""
            UPDATE sessions
            SET last_seen = CURRENT_TIMESTAMP
            WHERE token_hash = ?
        """, (token_hash,))

        return session["student_id"]


def resume_session(token):
    """
    Restore a student's session and return saved answers.

    Returns None if the token is invalid or expired.
    """

    student_id = validate_session(token)

    if student_id is None:
        return None

    with database_session() as connection:

        answers = connection.execute("""
            SELECT question_id, client_seq, answer, updated_at
            FROM answers
            WHERE student_id = ?
            ORDER BY question_id
        """, (student_id,)).fetchall()

        submission = connection.execute("""
            SELECT submitted_at
            FROM submissions
            WHERE student_id = ?
        """, (student_id,)).fetchone()

        return {
            "student_id": student_id,
            "answers": [dict(answer) for answer in answers],
            "submitted": submission is not None
        }
