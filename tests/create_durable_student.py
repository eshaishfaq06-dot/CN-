import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
import hashlib

from store import database_session


student_id = "DURABLETEST"
password = "DurableTest#2026"

salt = os.urandom(16)

password_hash = hashlib.pbkdf2_hmac(
    "sha256",
    password.encode(),
    salt,
    200000
)

with database_session() as connection:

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

print("DURABLETEST account ready")
