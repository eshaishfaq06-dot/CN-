import sys
from pathlib import Path
import os
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from store import database_session


students = [
    ("TCP201", "TCPTest#2026"),
    ("TCP202", "TCPTest#2026"),
    ("TCP203", "TCPTest#2026"),
    ("TCP301", "TCPTest#2026"),
    ("TCP302", "TCPTest#2026"),
    ("TCP303", "TCPTest#2026")
]

with database_session() as connection:

    for student_id, password in students:

        salt = os.urandom(16)

        password_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            salt,
            200000
        )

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
            password_hash.hex()
        ))

        print(f"{student_id} account ready")

print("TCP_NODELAY test accounts prepared.")