import json
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import store
from protocol import encode_message, receive_message
from session import create_session


HOST = "127.0.0.1"
STUDENT_ID = "SESSIONTEST"
QUESTION_ID = 1


def _find_available_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind((HOST, 0))
        return candidate.getsockname()[1]


def _launch_server(database_path, log_path):
    port = _find_available_port()

    bootstrap = (
        "import asyncio, sys; "
        "from pathlib import Path; "
        "import store; "
        "store.DATABASE = Path(sys.argv[1]); "
        "import server_async; "
        "server_async.PORT = int(sys.argv[2]); "
        "asyncio.run(server_async.start_server())"
    )

    with log_path.open("w", encoding="utf-8") as log_file:
        process = subprocess.Popen(
            [
                sys.executable,
                "-c",
                bootstrap,
                str(database_path),
                str(port),
            ],
            cwd=str(PROJECT_ROOT),
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )

    return process, port


def _wait_until_ready(process, port, log_path):
    deadline = time.monotonic() + 10

    while time.monotonic() < deadline:
        if process.poll() is not None:
            log = log_path.read_text(encoding="utf-8")
            raise AssertionError(
                "Test server exited before becoming ready.\n" + log
            )

        try:
            with socket.create_connection((HOST, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)

    log = log_path.read_text(encoding="utf-8")
    raise AssertionError(
        "Test server did not become ready within 10 seconds.\n" + log
    )


def _stop_server(process):
    if process.poll() is None:
        process.terminate()

        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    else:
        process.wait()


def _send_message(client, message):
    client.sendall(encode_message(message))
    return receive_message(client)


def _assert_persisted(request_id, expected_ack, expected_answer):
    with store.database_session() as connection:
        answer = connection.execute(
            """
            SELECT client_seq, answer
            FROM answers
            WHERE student_id = ? AND question_id = ?
            """,
            (STUDENT_ID, expected_ack["question_id"]),
        ).fetchone()

        answer_count = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM answers
            WHERE student_id = ? AND question_id = ?
            """,
            (STUDENT_ID, expected_ack["question_id"]),
        ).fetchone()["total"]

        processed = connection.execute(
            """
            SELECT response_json
            FROM processed_requests
            WHERE student_id = ? AND request_id = ?
            """,
            (STUDENT_ID, request_id),
        ).fetchone()

        processed_count = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM processed_requests
            WHERE student_id = ? AND request_id = ?
            """,
            (STUDENT_ID, request_id),
        ).fetchone()["total"]

    assert answer is not None
    assert answer["client_seq"] == expected_ack["sequence_number"]
    assert answer["answer"] == expected_answer
    assert answer_count == 1

    assert processed is not None
    assert json.loads(processed["response_json"]) == expected_ack
    assert processed_count == 1


def test_save_ack_survives_server_restart(tmp_path):
    # conftest.py patches store.DATABASE to this test's fresh tmp_path database.
    database_path = Path(store.DATABASE)
    token = create_session(STUDENT_ID)

    request_id = f"CRASH-RESTART-{uuid.uuid4()}"
    save_request = {
        "type": "SAVE",
        "question_id": QUESTION_ID,
        "client_seq": 1,
        "answer": "A",
        "request_id": request_id,
    }

    first_ack = None
    processes = []

    try:
        first_log = tmp_path / "server-first.log"
        first_process, first_port = _launch_server(database_path, first_log)
        processes.append(first_process)
        _wait_until_ready(first_process, first_port, first_log)

        with socket.create_connection((HOST, first_port), timeout=5) as client:
            resume_ack = _send_message(
                client,
                {"type": "RESUME", "token": token},
            )
            assert resume_ack["type"] == "RESUME_ACK"

            first_ack = _send_message(client, save_request)
            assert first_ack["type"] == "ACK"
            assert first_ack["sequence_number"] == save_request["client_seq"]
            assert first_ack["question_id"] == QUESTION_ID

        _stop_server(first_process)

        second_log = tmp_path / "server-second.log"
        second_process, second_port = _launch_server(database_path, second_log)
        processes.append(second_process)
        _wait_until_ready(second_process, second_port, second_log)

        _assert_persisted(request_id, first_ack, save_request["answer"])

        with socket.create_connection((HOST, second_port), timeout=5) as client:
            resume_ack = _send_message(
                client,
                {"type": "RESUME", "token": token},
            )
            assert resume_ack["type"] == "RESUME_ACK"

            recovered_answers = resume_ack["answers"]
            assert any(
                answer["question_id"] == QUESTION_ID
                and answer["client_seq"] == save_request["client_seq"]
                and answer["answer"] == save_request["answer"]
                for answer in recovered_answers
            )

            retry_ack = _send_message(client, save_request)
            assert retry_ack == first_ack

    finally:
        for process in processes:
            _stop_server(process)
