
import sqlite3
from pathlib import Path
from contextlib import contextmanager

# Database file location
DATABASE = Path(__file__).parent / "exam_server.db"


def get_connection():
    """Create a configured database connection."""

    connection = sqlite3.connect(
        DATABASE,
        timeout=10
    )

    connection.row_factory = sqlite3.Row

    # Enforce foreign-key relationships
    connection.execute("PRAGMA foreign_keys = ON")

    # Require durable commits
    connection.execute("PRAGMA synchronous = FULL")

    return connection


@contextmanager
def database_session():
    """Manage database transactions and close connections safely."""

    connection = get_connection()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_database():
    """Enable WAL mode and create all database tables."""

    with database_session() as connection:

        # Enable Write-Ahead Logging
        connection.execute("PRAGMA journal_mode = WAL")

        # Student accounts
        connection.execute("""
            CREATE TABLE IF NOT EXISTS students (
                student_id TEXT PRIMARY KEY,
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL
            )
        """)

        # Exam questions
        connection.execute("""
            CREATE TABLE IF NOT EXISTS questions (
                question_id INTEGER PRIMARY KEY,
                question_text TEXT NOT NULL,
                option_a TEXT NOT NULL,
                option_b TEXT NOT NULL,
                option_c TEXT NOT NULL,
                option_d TEXT NOT NULL
            )
        """)

        # Student answers
        connection.execute("""
            CREATE TABLE IF NOT EXISTS answers (
                student_id TEXT NOT NULL,
                question_id INTEGER NOT NULL,
                client_seq INTEGER NOT NULL,
                answer TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (student_id, question_id),

                FOREIGN KEY (student_id)
                    REFERENCES students(student_id),

                FOREIGN KEY (question_id)
                    REFERENCES questions(question_id)
            )
        """)

        # Final submissions
        connection.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                student_id TEXT PRIMARY KEY,
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (student_id)
                    REFERENCES students(student_id)
            )
        """)
        
        # Student sessions
        connection.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                student_id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP NOT NULL,

                FOREIGN KEY (student_id)
                    REFERENCES students(student_id)
            )
        """)

        # Previously processed requests (idempotency)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS processed_requests (
                student_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                response_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (student_id, request_id),

                FOREIGN KEY (student_id)
                    REFERENCES students(student_id)
            )
        """)


    print("Database initialized successfully.")


def verify_database():
    """Display database tables and journal mode."""

    with database_session() as connection:

        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            ORDER BY name
        """).fetchall()

        mode = connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]

        print("\nDatabase tables:")

        for table in tables:
            print("-", table["name"])

        print("\nJournal mode:", mode)


if __name__ == "__main__":
    initialize_database()
    verify_database()
