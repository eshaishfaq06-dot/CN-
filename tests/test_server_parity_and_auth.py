import asyncio
import hashlib
import secrets
import socket
import threading
import uuid

import pytest

import server_async
import server_threaded
import store
from limits import RateLimiter, RequestLimiter
from protocol import encode_message, receive_message


TEST_STUDENT_ID = "PARITY001"
TEST_STUDENT_ID_2 = "PARITY002"
TEST_PASSWORD = "ParityPassword#2026"


def _seed_student(student_id, password):
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        200000,
    ).hex()

    with store.database_session() as connection:
        connection.execute(
            """
            INSERT OR REPLACE INTO students (student_id, password_salt, password_hash)
            VALUES (?, ?, ?)
            """,
            (student_id, salt.hex(), password_hash),
        )


def _send(sock, payload):
    sock.sendall(encode_message(payload))
    return receive_message(sock)


def _start_threaded_server():
    server = server_threaded.ExamTCPServer(
        ("127.0.0.1", 0),
        server_threaded.ExamRequestHandler,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, server.server_address[1]


def _stop_threaded_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def _start_async_server_in_thread():
    ready = threading.Event()
    stop_holder = {}

    def runner():
        async def main():
            srv = await asyncio.start_server(
                server_async.handle_client,
                "127.0.0.1",
                0,
            )
            port = srv.sockets[0].getsockname()[1]
            loop = asyncio.get_running_loop()
            stop_event = asyncio.Event()
            stop_holder["port"] = port
            stop_holder["loop"] = loop
            stop_holder["stop_event"] = stop_event
            ready.set()
            await stop_event.wait()
            srv.close()
            await srv.wait_closed()

        asyncio.run(main())

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    assert ready.wait(timeout=5), "Async test server failed to start"
    return thread, stop_holder


def _stop_async_server_in_thread(thread, stop_holder):
    loop = stop_holder["loop"]
    stop_event = stop_holder["stop_event"]
    loop.call_soon_threadsafe(stop_event.set)
    thread.join(timeout=5)


@pytest.fixture(params=["threaded", "async"])
def running_server(request, monkeypatch):
    _seed_student(TEST_STUDENT_ID, TEST_PASSWORD)
    _seed_student(TEST_STUDENT_ID_2, TEST_PASSWORD)

    if request.param == "threaded":
        monkeypatch.setattr(server_threaded, "rate_limiter", RateLimiter(100))
        server, thread, port = _start_threaded_server()
        try:
            yield request.param, port
        finally:
            _stop_threaded_server(server, thread)
    else:
        monkeypatch.setattr(server_async, "rate_limiter", RateLimiter(100))
        thread, stop_holder = _start_async_server_in_thread()
        try:
            yield request.param, stop_holder["port"]
        finally:
            _stop_async_server_in_thread(thread, stop_holder)


def test_full_exam_lifecycle_parity(running_server):
    _, port = running_server

    with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
        # Unauthenticated requests must be rejected.
        unauth = _send(client, {"type": "GET_PAPER"})
        assert unauth["type"] == "ERROR"
        assert "LOGIN or RESUME" in unauth["message"]

        # Non-string login payload rejected.
        bad_type = _send(client, {"type": "LOGIN", "student_id": 123, "password": "x"})
        assert bad_type["type"] == "ERROR"

        # Wrong password rejected.
        bad_pw = _send(
            client,
            {"type": "LOGIN", "student_id": TEST_STUDENT_ID, "password": "wrong"},
        )
        assert bad_pw["type"] == "ERROR"
        assert "Invalid student ID or password" in bad_pw["message"]

        # Valid login returns LOGIN_ACK and session token.
        login_ack = _send(
            client,
            {"type": "LOGIN", "student_id": TEST_STUDENT_ID, "password": TEST_PASSWORD},
        )
        assert login_ack["type"] == "LOGIN_ACK"
        assert login_ack["student_id"] == TEST_STUDENT_ID
        assert isinstance(login_ack["token"], str) and len(login_ack["token"]) > 10
        assert isinstance(login_ack["remaining_time"], int)
        token = login_ack["token"]

        # Retrieve exam paper.
        paper = _send(client, {"type": "GET_PAPER"})
        assert paper["type"] == "PAPER"
        assert len(paper["questions"]) >= 1
        assert paper["questions"][0]["question_id"] == 1

        # Save answer and verify ACK.
        req_id = f"save-{uuid.uuid4()}"
        save_msg = {
            "type": "SAVE",
            "question_id": 1,
            "client_seq": 1,
            "answer": "A",
            "request_id": req_id,
        }
        save_ack = _send(client, save_msg)
        assert save_ack["type"] == "ACK"
        assert save_ack["sequence_number"] == 1
        assert save_ack["question_id"] == 1

        # Duplicate SAVE request_id replays original ACK.
        dup_ack = _send(client, save_msg)
        assert dup_ack == save_ack

        # Stale sequence rejected.
        stale_err = _send(
            client,
            {
                "type": "SAVE",
                "question_id": 1,
                "client_seq": 1,
                "answer": "B",
                "request_id": f"save-stale-{uuid.uuid4()}",
            },
        )
        assert stale_err["type"] == "ERROR"
        assert "Stale" in stale_err["message"]

        # Heartbeat acknowledged with sequence_number and remaining_time.
        hb_ack = _send(client, {"type": "HEARTBEAT", "sequence_number": 7})
        assert hb_ack["type"] == "ACK"
        assert hb_ack["sequence_number"] == 7
        assert isinstance(hb_ack["remaining_time"], int)

        # Unknown request type returns ERROR.
        unknown = _send(client, {"type": "PING"})
        assert unknown["type"] == "ERROR"

    # Reconnect on a new TCP socket and RESUME.
    with socket.create_connection(("127.0.0.1", port), timeout=5) as resumed:
        resume_ack = _send(resumed, {"type": "RESUME", "token": token})
        assert resume_ack["type"] == "RESUME_ACK"
        assert resume_ack["student_id"] == TEST_STUDENT_ID
        assert resume_ack["submitted"] is False
        assert len(resume_ack["answers"]) == 1
        assert resume_ack["answers"][0]["answer"] == "A"

        # Submit exam.
        submit_req = {
            "type": "SUBMIT",
            "sequence_number": 2,
            "request_id": f"submit-{uuid.uuid4()}",
        }
        submit_ack = _send(resumed, submit_req)
        assert submit_ack["type"] == "SUBMIT_ACK"
        assert submit_ack["sequence_number"] == 2

        # Duplicate SUBMIT replays original SUBMIT_ACK.
        assert _send(resumed, submit_req) == submit_ack

        # Post-submission SAVE is rejected.
        post_save = _send(
            resumed,
            {
                "type": "SAVE",
                "question_id": 1,
                "client_seq": 2,
                "answer": "C",
                "request_id": f"save-after-{uuid.uuid4()}",
            },
        )
        assert post_save["type"] == "ERROR"
        assert "already submitted" in post_save["message"].lower()

    # RESUME after submission reports submitted=True.
    with socket.create_connection(("127.0.0.1", port), timeout=5) as verify_sock:
        final_resume = _send(verify_sock, {"type": "RESUME", "token": token})
        assert final_resume["type"] == "RESUME_ACK"
        assert final_resume["submitted"] is True


def test_nat_aware_rate_limit_isolation(monkeypatch):
    _seed_student(TEST_STUDENT_ID, TEST_PASSWORD)
    _seed_student(TEST_STUDENT_ID_2, TEST_PASSWORD)
    monkeypatch.setattr(server_threaded, "rate_limiter", RateLimiter(maximum=2))

    server, thread, port = _start_threaded_server()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as c1, \
             socket.create_connection(("127.0.0.1", port), timeout=5) as c2:
            ack1 = _send(
                c1,
                {"type": "LOGIN", "student_id": TEST_STUDENT_ID, "password": TEST_PASSWORD},
            )
            ack2 = _send(
                c2,
                {"type": "LOGIN", "student_id": TEST_STUDENT_ID_2, "password": TEST_PASSWORD},
            )
            assert ack1["type"] == "LOGIN_ACK"
            assert ack2["type"] == "LOGIN_ACK"

            # Student 1 consumes its 2 req/s quota after login.
            assert _send(c1, {"type": "HEARTBEAT", "sequence_number": 1})["type"] == "ACK"
            assert _send(c1, {"type": "HEARTBEAT", "sequence_number": 2})["type"] == "ACK"
            limited = _send(c1, {"type": "HEARTBEAT", "sequence_number": 3})
            assert limited["type"] == "ERROR"
            assert "Rate limit" in limited["message"]

            # Student 2 on the same loopback IP (NAT scenario) is NOT blocked.
            assert _send(c2, {"type": "HEARTBEAT", "sequence_number": 1})["type"] == "ACK"
    finally:
        _stop_threaded_server(server, thread)


def test_threaded_request_limiter_busy_rejection(monkeypatch):
    _seed_student(TEST_STUDENT_ID, TEST_PASSWORD)
    busy_limiter = RequestLimiter(maximum=1)
    assert busy_limiter.acquire() is True
    monkeypatch.setattr(server_threaded, "request_limiter", busy_limiter)
    monkeypatch.setattr(server_threaded, "rate_limiter", RateLimiter(100))

    server, thread, port = _start_threaded_server()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
            resp = _send(client, {"type": "GET_PAPER"})
            assert resp["type"] == "ERROR"
            assert "Server busy" in resp["message"]
    finally:
        busy_limiter.release()
        _stop_threaded_server(server, thread)
