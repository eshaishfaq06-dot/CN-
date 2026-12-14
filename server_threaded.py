
import hashlib
import hmac
import json
import logging
import socket
import socketserver
import time

from protocol import encode_message
from store import database_session
from session import create_session, resume_session

from limits import (
    CLIENT_REQUEST_RATE,
    ConnectionLimiter,
    RequestLimiter,
    RateLimiter,
    MAX_CONNECTIONS,
    MAX_IN_FLIGHT_REQUESTS,
    READ_TIMEOUT,
    IDLE_TIMEOUT
)

from metrics import METRICS


# ==========================================
# RECEIVE THREADED MESSAGE
# ==========================================

def receive_threaded_message(sock):
    """
    Receive one complete message with separate idle
    and read timeouts.
    """

    # Wait for the first byte of a new message
    sock.settimeout(IDLE_TIMEOUT)

    first_byte = sock.recv(1)

    if not first_byte:
        raise ConnectionError("Client disconnected")

    # Receive the remaining header and body
    sock.settimeout(READ_TIMEOUT)

    remaining_header = bytearray()

    while len(remaining_header) < 3:

        chunk = sock.recv(3 - len(remaining_header))

        if not chunk:
            raise ConnectionError("Client disconnected")

        remaining_header.extend(chunk)

    header = first_byte + bytes(remaining_header)

    message_length = int.from_bytes(
        header,
        byteorder="big"
    )

    if message_length == 0 or message_length > 1024 * 1024:
        raise ValueError("Invalid message length")

    message_data = bytearray()

    while len(message_data) < message_length:

        chunk = sock.recv(
            message_length - len(message_data)
        )

        if not chunk:
            raise ConnectionError("Client disconnected")

        message_data.extend(chunk)

    return json.loads(
        message_data.decode("utf-8")
    )


# ==========================================
# SERVER CONFIGURATION
# ==========================================

HOST = "0.0.0.0"
PORT = 5000
# Demonstration duration: one hour from server startup
EXAM_DURATION_SECONDS = 3600
EXAM_DEADLINE = time.time() + EXAM_DURATION_SECONDS

# Resource limiters
connection_limiter = ConnectionLimiter(MAX_CONNECTIONS)

request_limiter = RequestLimiter(
    MAX_IN_FLIGHT_REQUESTS
)

rate_limiter = RateLimiter(CLIENT_REQUEST_RATE)

# Logging configuration
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def remaining_exam_time():
    """Return remaining time according to the server clock."""

    return max(
        0,
        int(EXAM_DEADLINE - time.time())
    )


def send_response(sock, response):
    """Send one framed response to the client."""

    sock.sendall(
        encode_message(response)
    )


def send_response_with_error_metric(sock, response):
    """Record failed sends for rejection responses, then preserve the error."""

    try:
        send_response(sock, response)
    except Exception:
        METRICS.record_error()
        raise


def verify_password(student_id, password):
    """
    Verify a student's PBKDF2 password hash.

    The database stores a hexadecimal salt and hash.
    """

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

        salt = bytes.fromhex(
            student["password_salt"]
        )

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


def make_error(message):
    """Create a standard error response."""

    return {
        "type": "ERROR",
        "message": message,
        "remaining_time": remaining_exam_time()
    }


# ==========================================
# REQUEST HANDLER
# ==========================================

class ExamRequestHandler(socketserver.BaseRequestHandler):
    """Handle one student's TCP connection."""

    def setup(self):

        self.student_id = None

        self.last_activity = time.monotonic()

        self.request.settimeout(READ_TIMEOUT)

        # Enable TCP keep-alive
        self.request.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_KEEPALIVE,
            1
        )

        # Reduce delay for small request-response messages
        self.request.setsockopt(
            socket.IPPROTO_TCP,
            socket.TCP_NODELAY,
            1
        )

        METRICS.connection_opened()

        logging.info(
            "Client connected: %s",
            self.client_address
        )

    def handle(self):
        """Receive and process requests until disconnect."""

        while True:

            try:

                message = receive_threaded_message(
                    self.request
                )

                self.last_activity = time.monotonic()

                start = time.perf_counter()
                METRICS.request_started()
                success = False
                request_slot_acquired = False

                try:

                    if not isinstance(message, dict):

                        send_response_with_error_metric(
                            self.request,
                            make_error("Invalid message")
                        )

                        continue

                    # Identify the client
                    client_id = (
                        self.student_id
                        if self.student_id
                        else str(self.client_address[0])
                    )

                    # ==================================
                    # RATE LIMITING
                    # ==================================

                    if not rate_limiter.allow_request(client_id):

                        send_response_with_error_metric(
                            self.request,
                            make_error("Rate limit exceeded")
                        )

                        continue

                    # ==================================
                    # REQUEST OVERLOAD PROTECTION
                    # ==================================

                    if not request_limiter.acquire():

                        send_response_with_error_metric(
                            self.request,
                            make_error(
                                "Server busy. Retry shortly."
                            )
                        )

                        continue

                    request_slot_acquired = True

                    # ==================================
                    # PROCESS REQUEST
                    # ==================================

                    try:

                        response = self.process_message(message)
                        response_success = (
                            response.get("type") != "ERROR"
                        )

                        send_response(
                            self.request,
                            response
                        )
                        success = response_success

                    except Exception:

                        METRICS.record_error()

                        logging.exception(
                            "Request processing failed"
                        )

                        send_response(
                            self.request,
                            make_error("Internal server error")
                        )

                finally:

                    if request_slot_acquired:
                        request_limiter.release()

                    METRICS.request_completed(
                        time.perf_counter() - start,
                        success
                    )

            except socket.timeout:

                logging.info(
                    "Client idle/read timeout: %s",
                    self.client_address
                )

                break

            except (
                ConnectionError,
                OSError,
                ValueError
            ):

                logging.info(
                    "Client disconnected: %s",
                    self.client_address
                )

                break

    # ==========================================
    # MESSAGE DISPATCHER
    # ==========================================

    def process_message(self, message):
        """Dispatch application protocol messages."""

        message_type = message.get("type")

        if message_type == "LOGIN":
            return self.login(message)

        if message_type == "RESUME":
            return self.resume(message)

        if self.student_id is None:
            return make_error(
                "Please LOGIN or RESUME first"
            )

        if message_type == "GET_PAPER":
            return self.get_paper()

        if message_type == "SAVE":
            return self.save_answer(message)

        if message_type == "HEARTBEAT":

            return {
                "type": "ACK",
                "sequence_number": message.get(
                    "sequence_number",
                    0
                ),
                "remaining_time": remaining_exam_time()
            }

        if message_type == "SUBMIT":
            return self.submit_exam(message)

        return make_error("Unknown request type")

    # ==========================================
    # LOGIN
    # ==========================================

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

    # ==========================================
    # RESUME SESSION
    # ==========================================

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

    # ==========================================
    # GET PAPER
    # ==========================================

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
            "questions": [
                dict(question)
                for question in questions
            ],
            "remaining_time": remaining_exam_time()
        }

    # ==========================================
    # SAVE ANSWER
    # ==========================================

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

            return make_error(
                "Invalid SAVE request"
            )

        response = {
            "type": "ACK",
            "sequence_number": client_seq,
            "question_id": question_id,
            "remaining_time": remaining_exam_time()
        }

        response_json = json.dumps(response)

        with database_session() as connection:

            # Do not allow answers after final submission
            submitted = connection.execute("""
                SELECT student_id
                FROM submissions
                WHERE student_id = ?
            """, (self.student_id,)).fetchone()

            if submitted:

                return make_error(
                    "Exam already submitted"
                )

            # Check whether this request was processed before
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

            # Read the current saved sequence number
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

            # Save the newest answer
            connection.execute("""
                INSERT INTO answers (
                    student_id, question_id, client_seq, answer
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

            # Remember the processed request
            connection.execute("""
                INSERT INTO processed_requests (
                    student_id, request_id, response_json
                )
                VALUES (?, ?, ?)
            """, (
                self.student_id,
                request_id,
                response_json
            ))

        # database_session commits before this response is returned.
        # Therefore the ACK is sent only after the database commit.
        return response

    # ==========================================
    # SUBMIT EXAM
    # ==========================================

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
                "sequence_number",
                0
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
                    student_id, request_id, response_json
                )
                VALUES (?, ?, ?)
            """, (
                self.student_id,
                request_id,
                json.dumps(response)
            ))

        return response

    # ==========================================
    # CONNECTION CLEANUP
    # ==========================================

    def finish(self):
        """Record connection closure."""

        METRICS.connection_closed()

        logging.info(
            "Connection closed: %s",
            self.client_address
        )


# ==========================================
# THREADED TCP SERVER
# ==========================================

class ExamTCPServer(
    socketserver.ThreadingMixIn,
    socketserver.TCPServer
):

    allow_reuse_address = True

    daemon_threads = True

    request_queue_size = 128

    def process_request(self, request, client_address):

        # Enforce maximum active connections
        if not connection_limiter.acquire():

            METRICS.connection_rejected()

            logging.warning(
                "Connection rejected: %s",
                client_address
            )

            request.close()

            return

        try:

            super().process_request(
                request,
                client_address
            )

        except Exception:

            # Release slot if thread creation fails
            connection_limiter.release()

            raise

    def process_request_thread(self, request, client_address):

        try:

            super().process_request_thread(
                request,
                client_address
            )

        finally:

            # Release connection slot when handler finishes
            connection_limiter.release()


# ==========================================
# START SERVER
# ==========================================

def start_server():

    with ExamTCPServer(
        (HOST, PORT),
        ExamRequestHandler
    ) as server:

        logging.info(
            "Online Exam Server started"
        )

        logging.info(
            "Listening on %s:%s",
            HOST,
            PORT
        )

        try:

            server.serve_forever()

        except KeyboardInterrupt:

            logging.info(
                "Server shutting down"
            )

        finally:

            server.server_close()

            METRICS.display()


if __name__ == "__main__":
    start_server()
