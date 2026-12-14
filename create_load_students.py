
import argparse
import hashlib
import secrets
from pathlib import Path

import store

PASSWORD = "LoadTest#2026"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--database")
    args = parser.parse_args()

    if args.count < 1:
        parser.error("--count must be at least 1")

    if args.database is not None:
        store.DATABASE = Path(args.database)
        store.initialize_database()

    with store.database_session() as connection:
        for number in range(1, args.count + 1):
            student_id = f"LOAD{number:03d}"

            salt = secrets.token_bytes(16)

            password_hash = hashlib.pbkdf2_hmac(
                "sha256",
                PASSWORD.encode("utf-8"),
                salt,
                200000
            ).hex()

            connection.execute("""
                INSERT OR IGNORE INTO students (
                    student_id,
                    password_salt,
                    password_hash
                )
                VALUES (?, ?, ?)
            """, (
                student_id,
                salt.hex(),
                password_hash
            ))

            print("Prepared account:", student_id)

    print("\nLoad-test account setup completed.")


if __name__ == "__main__":
    main()
