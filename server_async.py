
import asyncio
import hashlib
import hmac
import json
import logging
import socket
import time

from protocol import MAX_MESSAGE_SIZE, encode_message
from store import database_session
from session import create_session, resume_session

from limits import (
    ConnectionLimiter,
    RateLimiter,
    MAX_CONNECTIONS,
    MAX_IN_FLIGHT_REQUESTS,
    CLIENT_REQUEST_RATE,
    READ_TIMEOUT,
    IDLE_TIMEOUT
)

from metrics import METRICS


# ==========================================
# SERVER CONFIGURATION
# ==========================================

HOST = "127.0.0.1"
PORT = 5001

EXAM_DURATION_SECONDS = 3600
EXAM_DEADLINE = time.time() + EXAM_DURATION_SECONDS


# ==========================================
# RESOURCE LIMITERS
# ==========================================

MAX_WAITING_REQUESTS = 200
REQUEST_QUEUE_TIMEOUT = 5


class AsyncRequestLimiter:

    def __init__(
        self,
        maximum,
        maximum_waiting,
        timeout
    ):
        self.semaphore = asyncio.Semaphore(maximum)
        self.maximum_waiting = maximum_waiting
        self.timeout = timeout
        self.waiting_requests = 0

    async def acquire(self):

        # Acquire immediately if a processing slot is free.
        if not self.semaphore.locked():

            await self.semaphore.acquire()
            return True

        # Reject if the waiting queue is full.
        if self.waiting_requests >= self.maximum_waiting:
            return False

        # Register this request as waiting.
        self.waiting_requests += 1

        METRICS.set_queue_length(
            self.waiting_requests
        )

        try:

            await asyncio.wait_for(
                self.semaphore.acquire(),
                timeout=self.timeout
            )

            return True

        except asyncio.TimeoutError:

            return False

        finally:

            # Remove this request from the waiting count.
            self.waiting_requests -= 1

            METRICS.set_queue_length(
                self.waiting_requests
            )

    def release(self):

        self.semaphore.release()


connection_limiter = ConnectionLimiter(MAX_CONNECTIONS)

request_limiter = AsyncRequestLimiter(
    MAX_IN_FLIGHT_REQUESTS,
    MAX_WAITING_REQUESTS,
    REQUEST_QUEUE_TIMEOUT
)

rate_limiter = RateLimiter(CLIENT_REQUEST_RATE)


# ==========================================
# LOGGING CONFIGURATION
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def remaining_exam_time():
    """Return remaining exam time according to server clock."""

    return max(0, int(EXAM_DEADLINE - time.time()))


def make_error(message):
    """Create a standard error response."""

    return {
        "type": "ERROR",
        "message": message,
        "remaining_time": remaining_exam_time()
    }


def verify_password(student_id, password):
    """Verify a student's PBKDF2 password hash."""

    if not isinstance(password, str):
        return False

    with database_session() as connection:

        student = connection.execute("""
            SELECT password_salt, password_hash
            FROM students
            WHERE student_id = ?
        """, (student_id,)).fetchone()

    if student is None:
        return False

    try:

        salt = bytes.fromhex(student["password_salt"])

        calculated_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            200000
        ).hex()

    except (ValueError, TypeError):
        return False

    return hmac.compare_digest(
        calculated_hash,
        student["password_hash"]
    )


# ==========================================
# ASYNCHRONOUS TCP MESSAGE RECEIVING
# ==========================================

async def receive_message(reader):
    """
    Receive one complete length-prefixed JSON message.
    """

    first_byte = await asyncio.wait_for(
        reader.readexactly(1),
        timeout=IDLE_TIMEOUT
    )

    remaining_header = await asyncio.wait_for(
        reader.readexactly(3),
        timeout=READ_TIMEOUT
    )

    header = first_byte + remaining_header

    message_length = int.from_bytes(
        header,
        byteorder="big"
    )

    if message_length == 0 or message_length > MAX_MESSAGE_SIZE:
        raise ValueError("Invalid message length")

    message_data = await asyncio.wait_for(
        reader.readexactly(message_length),
        timeout=READ_TIMEOUT
    )

    return json.loads(message_data.decode("utf-8"))


# ==========================================
# ASYNCHRONOUS TCP RESPONSE SENDING
# ==========================================

async def send_response(writer, response):
    """Send one framed response asynchronously."""

    writer.write(encode_message(response))

    await writer.drain()


async def send_response_with_error_metric(writer, response):
    """Record failed rejection sends, then preserve the error."""

    try:
        await send_response(writer, response)
    except asyncio.CancelledError:
        METRICS.record_error()
        raise
    except Exception:
        METRICS.record_error()
        raise


# ==========================================
# ASYNC EXAM CLIENT HANDLER
# ==========================================

class AsyncExamClient:

    def __init__(self, reader, writer):

        self.reader = reader
        self.writer = writer

        self.student_id = None

        self.address = writer.get_extra_info("peername")

    async def process_message(self, message):

        message_type = message.get("type")

        if message_type == "LOGIN":

            return await asyncio.to_thread(
                self.login,
                message
            )

        if message_type == "RESUME":

            return await asyncio.to_thread(
                self.resume,
                message
            )

        if self.student_id is None:

            return make_error(
                "Please LOGIN or RESUME first"
            )

        if message_type == "GET_PAPER":

            return await asyncio.to_thread(
                self.get_paper
            )

        if message_type == "SAVE":

            return await asyncio.to_thread(
                self.save_answer,
                message
            )

        if message_type == "HEARTBEAT":

            return {
                "type": "ACK",
                "sequence_number": message.get(
                    "sequence_number", 0
                ),
                "remaining_time": remaining_exam_time()
            }

        if message_type == "SUBMIT":

            return await asyncio.to_thread(
                self.submit_exam,
                message
            )

        return make_error("Unknown request type")

    # --------------------------------------
    # LOGIN
    # --------------------------------------

    def login(self, message):

        student_id = message.get("student_id")
        password = message.get("password")

        if (
            not isinstance(student_id, str)
            or not isinstance(password, str)
        ):

            return make_error(
                "Invalid login information"
            )

        if not verify_password(student_id, password):

            return make_error(
                "Invalid student ID or password"
            )

        token = create_session(student_id)

        self.student_id = student_id

        return {
            "type": "LOGIN_ACK",
            "student_id": student_id,
            "token": token,
            "remaining_time": remaining_exam_time()
        }

    # --------------------------------------
    # RESUME EXAM
    # --------------------------------------

    def resume(self, message):

        token = message.get("token")

        result = resume_session(token)

        if result is None:

            return make_error(
                "Session invalid or expired"
            )

        self.student_id = result["student_id"]

        return {
            "type": "RESUME_ACK",
            "student_id": result["student_id"],
            "answers": result["answers"],
            "submitted": result["submitted"],
            "remaining_time": remaining_exam_time()
        }

    # --------------------------------------
    # GET EXAM PAPER
    # --------------------------------------

    def get_paper(self):

        with database_session() as connection:

            questions = connection.execute("""
                SELECT question_id, question_text,
                       option_a, option_b, option_c, option_d
                FROM questions
                ORDER BY question_id
            """).fetchall()

        return {
            "type": "PAPER",
            "questions": [dict(q) for q in questions],
            "remaining_time": remaining_exam_time()
        }

    # --------------------------------------
    # SAVE ANSWER
    # --------------------------------------

    def save_answer(self, message):

        question_id = message.get("question_id")
        client_seq = message.get("client_seq")
        answer = message.get("answer")
        request_id = message.get("request_id")

        if (
            not isinstance(question_id, int)
            or not isinstance(client_seq, int)
            or client_seq < 1
            or not isinstance(answer, str)
            or not isinstance(request_id, str)
            or not request_id
        ):

            return make_error("Invalid SAVE request")

        response = {
            "type": "ACK",
            "sequence_number": client_seq,
            "question_id": question_id,
            "remaining_time": remaining_exam_time()
        }

        response_json = json.dumps(response)

        with database_session() as connection:

            submitted = connection.execute("""
                SELECT student_id
                FROM submissions
                WHERE student_id = ?
            """, (self.student_id,)).fetchone()

            if submitted:

                return make_error(
                    "Exam already submitted"
                )

            previous = connection.execute("""
                SELECT response_json
                FROM processed_requests
                WHERE student_id = ? AND request_id = ?
            """, (
                self.student_id,
                request_id
            )).fetchone()

            if previous:

                return json.loads(
                    previous["response_json"]
                )

            existing = connection.execute("""
                SELECT client_seq
                FROM answers
                WHERE student_id = ? AND question_id = ?
            """, (
                self.student_id,
                question_id
            )).fetchone()

            if existing and client_seq <= existing["client_seq"]:

                return make_error(
                    "Stale or duplicate answer sequence"
                )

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
            """, (
                self.student_id,
                question_id,
                client_seq,
                answer
            ))

            connection.execute("""
                INSERT INTO processed_requests (
                    student_id,
                    request_id,
                    response_json
                )
                VALUES (?, ?, ?)
            """, (
                self.student_id,
                request_id,
                response_json
            ))

        return response

    # --------------------------------------
    # SUBMIT EXAM
    # --------------------------------------

    def submit_exam(self, message):

        request_id = message.get("request_id")

        if (
            not isinstance(request_id, str)
            or not request_id
        ):

            return make_error(
                "SUBMIT requires a request ID"
            )

        response = {
            "type": "SUBMIT_ACK",
            "sequence_number": message.get(
                "sequence_number", 0
            ),
            "remaining_time": remaining_exam_time()
        }

        with database_session() as connection:

            previous = connection.execute("""
                SELECT response_json
                FROM processed_requests
                WHERE student_id = ? AND request_id = ?
            """, (
                self.student_id,
                request_id
            )).fetchone()

            if previous:

                return json.loads(
                    previous["response_json"]
                )

            connection.execute("""
                INSERT OR IGNORE INTO submissions (student_id)
                VALUES (?)
            """, (self.student_id,))

            connection.execute("""
                INSERT INTO processed_requests (
                    student_id,
                    request_id,
                    response_json
                )
                VALUES (?, ?, ?)
            """, (
                self.student_id,
                request_id,
                json.dumps(response)
            ))

        return response


# ==========================================
# HANDLE ONE CLIENT CONNECTION
# ==========================================

async def handle_client(reader, writer):

    address = writer.get_extra_info("peername")

    # Enforce maximum active connections

    if not connection_limiter.acquire():

        METRICS.connection_rejected()

        logging.warning(
            "Connection rejected: %s",
            address
        )

        writer.close()

        try:
            await writer.wait_closed()
        except OSError:
            pass

        return

    METRICS.connection_opened()

    client = AsyncExamClient(reader, writer)

    client_socket = writer.get_extra_info("socket")

    if client_socket is not None:

        try:

            client_socket.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_KEEPALIVE,
                1
            )

            client_socket.setsockopt(
                socket.IPPROTO_TCP,
                socket.TCP_NODELAY,
                1
            )

        except OSError:

            logging.warning(
                "Could not configure TCP socket options"
            )

    logging.info(
        "Client connected: %s",
        address
    )

    try:

        while True:

            try:

                message = await receive_message(reader)

            except asyncio.TimeoutError:

                logging.info(
                    "Client timed out: %s",
                    address
                )

                break

            start = time.perf_counter()
            METRICS.request_started()
            success = False
            request_slot_acquired = False

            try:

                if not isinstance(message, dict):

                    await send_response_with_error_metric(
                        writer,
                        make_error("Invalid message")
                    )

                    continue

                # Rate limit by student ID after login.
                # Before login, use the client's IP address.

                client_id = (
                    client.student_id
                    if client.student_id
                    else str(address[0])
                )

                if not rate_limiter.allow_request(client_id):

                    await send_response_with_error_metric(
                        writer,
                        make_error("Rate limit exceeded")
                    )

                    continue

                # ======================================
                # BOUNDED ASYNC REQUEST QUEUE
                # ======================================

                if not await request_limiter.acquire():

                    await send_response_with_error_metric(
                        writer,
                        make_error(
                            "Server busy. Retry shortly."
                        )
                    )

                    continue

                request_slot_acquired = True

                # ======================================
                # PROCESS REQUEST
                # ======================================

                try:

                    response = await client.process_message(
                        message
                    )

                    response_success = (
                        response.get("type") != "ERROR"
                    )

                    try:
                        await send_response(
                            writer,
                            response
                        )
                    except asyncio.CancelledError:
                        METRICS.record_error()
                        raise

                    success = response_success

                except Exception:

                    METRICS.record_error()

                    logging.exception(
                        "Request processing failed"
                    )

                    await send_response(
                        writer,
                        make_error("Internal server error")
                    )

            finally:

                if request_slot_acquired:
                    request_limiter.release()

                METRICS.request_completed(
                    time.perf_counter() - start,
                    success
                )

    except (
        ConnectionError,
        OSError,
        asyncio.IncompleteReadError,
        ValueError,
        json.JSONDecodeError
    ):

        logging.info(
            "Client disconnected: %s",
            address
        )

    finally:

        writer.close()

        try:
            await writer.wait_closed()
        except OSError:
            pass

        METRICS.connection_closed()

        connection_limiter.release()

        logging.info(
            "Connection closed: %s",
            address
        )


# ==========================================
# START ASYNC SERVER
# ==========================================

async def start_server():

    server = await asyncio.start_server(
        handle_client,
        HOST,
        PORT,
        backlog=128
    )

    logging.info("Async Online Exam Server started")

    logging.info(
        "Listening on %s:%s",
        HOST,
        PORT
    )

    logging.info("Concurrency model: asyncio")

    try:

        async with server:
            await server.serve_forever()

    finally:

        server.close()

        await server.wait_closed()

        METRICS.display()


# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    try:

        asyncio.run(start_server())

    except KeyboardInterrupt:

        logging.info(
            "Async server shutting down"
        )
