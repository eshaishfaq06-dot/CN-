import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from store import database_session

with database_session() as connection:
    questions = connection.execute(
        "SELECT * FROM questions"
    ).fetchall()

    for question in questions:
        print(dict(question))