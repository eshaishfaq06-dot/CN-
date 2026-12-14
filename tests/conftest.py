
import pytest

import store


@pytest.fixture(autouse=True)
def isolated_test_database(tmp_path, monkeypatch):

    # Create a separate temporary database for this test.
    test_database = tmp_path / "exam_test.db"

    # Redirect store.py to the temporary database.
    monkeypatch.setattr(
        store,
        "DATABASE",
        test_database
    )

    # Create all database tables.
    store.initialize_database()

    # Add test students and one test question.
    with store.database_session() as connection:

        connection.executemany("""
            INSERT INTO students (
                student_id,
                password_salt,
                password_hash
            )
            VALUES (?, ?, ?)
        """, [
            ("SESSIONTEST", "testsalt", "testhash"),
            ("DURABLETEST", "testsalt", "testhash")
        ])

        connection.execute("""
            INSERT INTO questions (
                question_id,
                question_text,
                option_a,
                option_b,
                option_c,
                option_d
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            1,
            "Temporary test question",
            "Option A",
            "Option B",
            "Option C",
            "Option D"
        ))

    yield
