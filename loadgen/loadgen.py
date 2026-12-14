
import json
import math
import socket
import time
import threading
import statistics
import random
import argparse
import ipaddress
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from protocol import encode_message, receive_message


HOST = "127.0.0.1"
PORT = 5000

SOURCE_IPS = []
TCP_NODELAY_ENABLED = 0

NUMBER_OF_CLIENTS = 50
BURST_SIZE = 5
BURST_INTERVAL = 1.2

AUTOSAVE_INTERVAL = 2.0
HEARTBEAT_INTERVAL = 5.0

DISCONNECT_CHANCE = 0.10

SLOW_CLIENT_CHANCE = 0.10
SLOW_CLIENT_DELAY = 3.0

DEADLINE_SPIKE = False
DEADLINE_SPIKE_CLIENTS = 20
SUBMIT_SPIKE = False
SUBMIT_BARRIER = None

CLIENT_PREFIX = "LOAD"
CLIENT_START = 1
CLIENT_PASSWORD = "LoadTest#2026"

RESULTS = []
RESULT_LOCK = threading.Lock()
WORKER_JOIN_TIMEOUT = 45.0
SOCKET_TIMEOUT = 10.0


# ---------------- PERCENTILE HELPER ----------------

def calculate_percentile(values, percentile):

    if not values:
        return None

    if not 0 <= percentile <= 1:
        raise ValueError("percentile must be between 0 and 1")

    ordered = sorted(values)

    position = (len(ordered) - 1) * percentile

    lower_index = int(position)
    upper_index = min(lower_index + 1, len(ordered) - 1)

    fraction = position - lower_index

    return (
        ordered[lower_index]
        + fraction * (
            ordered[upper_index] - ordered[lower_index]
        )
    )


def select_client_scenarios(
    client_numbers,
    seed,
    slow_client_chance,
    disconnect_chance
):
    rng = random.Random(seed)
    return {
        number: {
            "slow_client": rng.random() < slow_client_chance,
            "random_disconnect": rng.random() < disconnect_chance
        }
        for number in client_numbers
    }


def calculate_save_latency_statistics(values):
    if not values:
        return {
            "sample_count": 0,
            "mean_seconds": None,
            "p50_seconds": None,
            "p95_seconds": None,
            "p99_seconds": None,
            "maximum_seconds": None,
            "standard_deviation_seconds": None
        }

    return {
        "sample_count": len(values),
        "mean_seconds": statistics.mean(values),
        "p50_seconds": calculate_percentile(values, 0.50),
        "p95_seconds": calculate_percentile(values, 0.95),
        "p99_seconds": calculate_percentile(values, 0.99),
        "maximum_seconds": max(values),
        "standard_deviation_seconds": (
            statistics.stdev(values) if len(values) >= 2 else None
        )
    }


def calculate_jains_fairness_index(throughputs):
    if not throughputs:
        return None

    sum_throughputs = sum(throughputs)
    sum_squared_throughputs = sum(
        throughput ** 2 for throughput in throughputs
    )

    if sum_squared_throughputs == 0:
        return None

    return (
        sum_throughputs ** 2
        / (len(throughputs) * sum_squared_throughputs)
    )


def build_experiment_report(
    run_id,
    seed,
    args,
    results,
    measurement_interval_seconds,
    started_at_utc,
    completed_at_utc
):
    measurement_interval_seconds = max(
        0.0, measurement_interval_seconds
    )
    per_client = []
    all_save_latencies = []

    for result in results:
        save_latencies = list(result.get("save_latencies", []))
        save_ack_count = len(save_latencies)
        all_save_latencies.extend(save_latencies)
        throughput = (
            save_ack_count / measurement_interval_seconds
            if measurement_interval_seconds > 0
            else None
        )

        per_client.append({
            "client_id": result["client"],
            "status": result["status"],
            "slow_client": result.get("slow_client", False),
            "random_disconnect_selected": result.get(
                "random_disconnect", False
            ),
            "save_ack_count": save_ack_count,
            "save_latency_samples_seconds": save_latencies,
            "elapsed_seconds": result.get("elapsed_seconds"),
            "save_ack_throughput_per_second": throughput,
            "error": result.get("error"),
            "heartbeats": result.get("heartbeats", 0),
            "submit_status": result.get("submit_status", "NOT_REQUESTED"),
            "submit_latency_seconds": result.get("submit_latency")
        })

    successful_count = sum(
        1 for result in results if result["status"] == "SUCCESS"
    )
    failed_count = len(results) - successful_count
    throughputs = [
        client["save_ack_throughput_per_second"]
        for client in per_client
        if client["save_ack_throughput_per_second"] is not None
    ]

    configuration_fields = (
        "host",
        "port",
        "source_ips",
        "tcp_nodelay",
        "clients",
        "burst_size",
        "burst_interval",
        "autosave_interval",
        "heartbeat_interval",
        "disconnect_chance",
        "slow_client_chance",
        "slow_client_delay",
        "deadline_spike",
        "spike_clients",
        "submit_spike",
        "reconnect_and_resume",
        "client_prefix",
        "client_start"
    )
    configuration = {
        field: getattr(args, field, None)
        for field in configuration_fields
    }
    if configuration["source_ips"] is not None:
        configuration["source_ips"] = list(configuration["source_ips"])

    return {
        "run_id": run_id,
        "seed": seed,
        "started_at_utc": started_at_utc,
        "completed_at_utc": completed_at_utc,
        "configuration": configuration,
        "measurement_interval": {
            "seconds": measurement_interval_seconds,
            "definition": (
                "Common interval from loadgen client-launch start until "
                "all worker outcomes are collected or the worker deadline "
                "is reached."
            )
        },
        "summary": {
            "total_clients": len(results),
            "successful_clients": successful_count,
            "failed_clients": failed_count,
            "failure_rate": (
                failed_count / len(results) if results else None
            ),
            "acknowledged_save_operations": len(all_save_latencies),
            "save_latency_statistics": (
                calculate_save_latency_statistics(all_save_latencies)
            ),
            "jains_save_ack_throughput_fairness_index": (
                calculate_jains_fairness_index(throughputs)
            ),
            "fairness_definition": (
                "Jain's index over each client's acknowledged SAVE ACKs "
                "per second, using the same common measurement interval "
                "for every configured client, including failed clients."
            )
        },
        "clients": per_client
    }


def export_experiment_json(report, output_path):
    output_path = Path(output_path)
    serialized_report = json.dumps(
        report,
        indent=2,
        allow_nan=False
    ) + "\n"

    with output_path.open("x", encoding="utf-8") as output_file:
        output_file.write(serialized_report)

    return output_path


def register_client_result(student_id, slow_client, random_disconnect=False):
    result = {
        "client": student_id,
        "status": "RUNNING",
        "slow_client": slow_client,
        "random_disconnect": random_disconnect,
        "save_latencies": [],
        "elapsed_seconds": None,
        "_started_at_monotonic": time.perf_counter(),
        "submit_status": "NOT_REQUESTED",
        "submit_latency": None
    }

    with RESULT_LOCK:
        RESULTS.append(result)

    return result


def record_save_latency(result, latency):
    with RESULT_LOCK:
        if result["status"] == "RUNNING":
            result["save_latencies"].append(latency)


def finish_client_result(result, values):
    with RESULT_LOCK:
        if result["status"] == "RUNNING":
            result.update(values)


def mark_client_timed_out(result, reason):
    finish_client_result(result, {
        "status": "FAILED",
        "error": reason,
        "elapsed_seconds": (
            time.perf_counter() - result["_started_at_monotonic"]
        ),
        "submit_status": (
            "FAILED" if SUBMIT_SPIKE else "NOT_REQUESTED"
        ),
        "submit_latency": None
    })


def ensure_worker_active(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Worker cancelled after load-test deadline")


def snapshot_results():
    with RESULT_LOCK:
        return [
            {
                **result,
                "save_latencies": list(result.get("save_latencies", []))
            }
            for result in RESULTS
        ]


def join_worker_threads(threads, timeout=WORKER_JOIN_TIMEOUT):
    deadline = time.monotonic() + timeout

    for thread in threads:
        remaining = deadline - time.monotonic()

        if remaining <= 0:
            break

        thread.join(timeout=remaining)

    return [thread for thread in threads if thread.is_alive()]


# ---------------- COMMAND LINE CONFIGURATION ----------------

def configure_arguments():

    parser = argparse.ArgumentParser(
        description="Online Exam Server Load Generator"
    )

    parser.add_argument(
        "--host",
        type=str,
        default=HOST,
        help="Server IP address"
    )

    parser.add_argument(
        "--port",
        type=int,
        default=PORT,
        help="Server port"
    )

    parser.add_argument(
        "--source-ips",
        type=str,
        default="",
        help="Comma-separated local IPv4 addresses for client source binding"
    )

    parser.add_argument(
        "--tcp-nodelay",
        type=int,
        choices=[0, 1],
        default=0,
        help="TCP_NODELAY setting: 0 enables Nagle, 1 disables Nagle"
    )

    parser.add_argument(
        "--client-prefix",
        type=str,
        default=CLIENT_PREFIX,
        help="Prefix for generated student IDs"
    )

    parser.add_argument(
        "--client-password",
        default=CLIENT_PASSWORD,
        help="Password used by simulated clients"
    )

    parser.add_argument(
        "--client-start",
        type=int,
        default=CLIENT_START,
        help="Starting client number"
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Seed for reproducible slow-client and disconnect selection"
    )

    parser.add_argument(
        "--run-id",
        type=str,
        default=None,
        help="Experiment identifier (generated automatically when omitted)"
    )

    parser.add_argument(
        "--results-json",
        type=Path,
        default=None,
        help="Export results to a new JSON file; existing files are not overwritten"
    )

    parser.add_argument(
        "--clients",
        type=int,
        default=NUMBER_OF_CLIENTS,
        help="Number of simulated clients"
    )

    parser.add_argument(
        "--burst-size",
        type=int,
        default=BURST_SIZE,
        help="Number of clients started in each normal burst"
    )

    parser.add_argument(
        "--burst-interval",
        type=float,
        default=BURST_INTERVAL,
        help="Delay between normal client bursts"
    )

    parser.add_argument(
        "--autosave-interval",
        type=float,
        default=AUTOSAVE_INTERVAL,
        help="Delay between auto-save operations"
    )

    parser.add_argument(
        "--heartbeat-interval",
        type=float,
        default=HEARTBEAT_INTERVAL,
        help="Interval between heartbeats"
    )

    parser.add_argument(
        "--disconnect-chance",
        type=float,
        default=DISCONNECT_CHANCE,
        help="Random disconnection probability (0 to 1)"
    )

    parser.add_argument(
        "--reconnect-and-resume",
        action="store_true",
        help="Reconnect after the saves and verify the saved answer"
    )

    parser.add_argument(
        "--slow-client-chance",
        type=float,
        default=SLOW_CLIENT_CHANCE,
        help="Slow client probability (0 to 1)"
    )

    parser.add_argument(
        "--slow-client-delay",
        type=float,
        default=SLOW_CLIENT_DELAY,
        help="Extra delay for slow clients"
    )

    parser.add_argument(
        "--deadline-spike",
        action="store_true",
        help="Enable simultaneous deadline-spike arrivals"
    )

    parser.add_argument(
        "--spike-clients",
        type=int,
        default=DEADLINE_SPIKE_CLIENTS,
        help="Number of simultaneous spike clients"
    )

    parser.add_argument(
        "--submit-spike",
        action="store_true",
        help="Enable synchronized simultaneous exam submissions"
    )

    args = parser.parse_args()

    # Validate server configuration

    if not args.host.strip():
        parser.error("--host cannot be empty")

    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    # Validate optional source IPv4 addresses

    source_ips = []

    if args.source_ips.strip():

        for value in args.source_ips.split(","):

            value = value.strip()

            try:
                address = ipaddress.ip_address(value)

            except ValueError:
                parser.error(
                    f"Invalid source IP address: {value}"
                )

            if address.version != 4:
                parser.error(
                    f"Only IPv4 source addresses are supported: {value}"
                )

            if value in source_ips:
                parser.error(
                    f"Duplicate source IP address: {value}"
                )

            source_ips.append(value)

    args.source_ips = source_ips

    # Validate client identification

    if not args.client_prefix.strip():
        parser.error("--client-prefix cannot be empty")

    if args.run_id is not None and not args.run_id.strip():
        parser.error("--run-id cannot be empty")

    if not args.client_password:
        parser.error("--client-password cannot be empty")

    if args.client_start < 1:
        parser.error("--client-start must be at least 1")

    if args.clients < 1:
        parser.error("--clients must be at least 1")


    # Validate load test configuration

    if args.burst_size < 1:
        parser.error("--burst-size must be at least 1")

    if args.burst_interval < 0:
        parser.error("--burst-interval cannot be negative")

    if args.autosave_interval < 0:
        parser.error("--autosave-interval cannot be negative")

    if args.heartbeat_interval <= 0:
        parser.error("--heartbeat-interval must be greater than 0")

    if not 0 <= args.disconnect_chance <= 1:
        parser.error("--disconnect-chance must be between 0 and 1")

    if not 0 <= args.slow_client_chance <= 1:
        parser.error("--slow-client-chance must be between 0 and 1")

    if args.slow_client_delay < 0:
        parser.error("--slow-client-delay cannot be negative")

    if args.spike_clients < 1:
        parser.error("--spike-clients must be at least 1")

    if args.submit_spike and args.deadline_spike:
        parser.error(
            "--submit-spike and --deadline-spike cannot be used together"
        )

    if args.reconnect_and_resume and args.submit_spike:
        parser.error(
            "--reconnect-and-resume cannot be used with --submit-spike; "
            "resume requires an active, unsubmitted exam session"
        )

    return args


# ---------------- HEARTBEAT FUNCTION ----------------

def send_heartbeat(client, sequence_number):

    heartbeat_request = {
        "type": "HEARTBEAT",
        "sequence_number": sequence_number
    }

    client.sendall(encode_message(heartbeat_request))

    heartbeat_response = receive_message(client)

    if (
        heartbeat_response.get("type") != "ACK"
        or heartbeat_response.get("sequence_number") != sequence_number
    ):
        raise RuntimeError(
            f"Heartbeat {sequence_number} was not acknowledged: "
            f"{heartbeat_response}"
        )

    return 1


def wait_for_worker(delay, cancel_event):
    if cancel_event is not None:
        if cancel_event.wait(delay):
            raise RuntimeError(
                "Worker cancelled after load-test deadline"
            )
    else:
        time.sleep(delay)


# ---------------- PERIODIC HEARTBEAT SCHEDULER ----------------

def wait_with_heartbeats(
    client,
    wait_seconds,
    next_heartbeat,
    heartbeat_sequence,
    heartbeat_count,
    cancel_event=None
):

    wait_end = time.monotonic() + wait_seconds

    while time.monotonic() < wait_end:

        ensure_worker_active(cancel_event)

        now = time.monotonic()

        if now >= next_heartbeat:

            heartbeat_count += send_heartbeat(
                client,
                heartbeat_sequence
            )

            heartbeat_sequence += 1

            next_heartbeat = (
                time.monotonic() + HEARTBEAT_INTERVAL
            )

        remaining = wait_end - time.monotonic()

        wait_for_worker(
            min(0.1, max(0, remaining)),
            cancel_event
        )

    return (
        next_heartbeat,
        heartbeat_sequence,
        heartbeat_count
    )


# ---------------- CLIENT CONNECTION ----------------

def create_client_connection(client_number):

    client = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    try:

        client.settimeout(SOCKET_TIMEOUT)

        # Configure TCP_NODELAY

        client.setsockopt(
            socket.IPPROTO_TCP,
            socket.TCP_NODELAY,
            TCP_NODELAY_ENABLED
        )

        # Bind to configured local source IP if provided

        if SOURCE_IPS:

            index = (
                client_number - CLIENT_START
            ) % len(SOURCE_IPS)

            source_ip = SOURCE_IPS[index]

            client.bind((source_ip, 0))

        # Connect to exam server

        client.connect((HOST, PORT))

        return client

    except Exception:

        client.close()
        raise


def reconnect_and_resume(
    client_number,
    original_session_token,
    expected_student_id,
    question_id,
    expected_saved_answer,
    cancel_event=None,
    max_attempts=3,
    initial_delay=0.1,
    max_delay=1.0
):
    """Reconnect and verify a session; caller must close the returned socket."""
    if (
        not isinstance(max_attempts, int)
        or isinstance(max_attempts, bool)
        or max_attempts < 1
    ):
        raise ValueError("max_attempts must be a positive integer")

    for delay, name in (
        (initial_delay, "initial_delay"),
        (max_delay, "max_delay")
    ):
        if (
            not isinstance(delay, (int, float))
            or isinstance(delay, bool)
            or not math.isfinite(delay)
            or delay < 0
        ):
            raise ValueError(f"{name} must be a finite non-negative number")

    if max_delay < initial_delay:
        raise ValueError("max_delay must be at least initial_delay")

    backoff_delay = initial_delay

    for attempt in range(1, max_attempts + 1):
        ensure_worker_active(cancel_event)
        client = None

        try:
            client = create_client_connection(client_number)
            client.settimeout(SOCKET_TIMEOUT)
            ensure_worker_active(cancel_event)
            client.sendall(encode_message({
                "type": "RESUME",
                "token": original_session_token
            }))
            response = receive_message(client)
            ensure_worker_active(cancel_event)

            if (
                response.get("type") != "RESUME_ACK"
                or response.get("student_id") != expected_student_id
            ):
                raise RuntimeError(
                    "Session resume failed: "
                    f"{response.get('message', response)}"
                )

            answers = response.get("answers", [])
            if not any(
                answer.get("question_id") == question_id
                and answer.get("answer") == expected_saved_answer
                for answer in answers
                if isinstance(answer, dict)
            ):
                raise RuntimeError(
                    f"Resumed session is missing the saved answer "
                    f"for question {question_id}"
                )

            return client, response, attempt

        except (ConnectionError, TimeoutError):
            if client is not None:
                client.close()
            if attempt == max_attempts:
                raise

            ensure_worker_active(cancel_event)
            wait_for_worker(
                random.uniform(0, min(backoff_delay, max_delay)),
                cancel_event
            )
            backoff_delay = min(max_delay, backoff_delay * 2)

        except Exception:
            if client is not None:
                client.close()
            raise


# ---------------- EXAM CLIENT ----------------

def exam_client(
    client_number,
    result_record=None,
    cancel_event=None,
    disconnect_selected=None,
    reconnect_and_resume_enabled=False
):

    start_time = time.perf_counter()

    student_id = f"{CLIENT_PREFIX}{client_number:03d}"

    if result_record is None:
        is_slow_client = (
            random.random() < SLOW_CLIENT_CHANCE
        )
        result_record = register_client_result(
            student_id,
            is_slow_client
        )
    else:
        is_slow_client = result_record["slow_client"]

    if is_slow_client:

        print(
            f"Client {student_id} selected as a slow client"
        )

    try:

        ensure_worker_active(cancel_event)

        with create_client_connection(client_number) as client:

            client.settimeout(SOCKET_TIMEOUT)

            # 1. Login

            login_request = {
                "type": "LOGIN",
                "student_id": student_id,
                "password": CLIENT_PASSWORD
            }

            client.sendall(encode_message(login_request))

            login_response = receive_message(client)
            ensure_worker_active(cancel_event)

            if login_response.get("type") != "LOGIN_ACK":

                raise Exception(
                    f"Login failed: {login_response.get('message', login_response)}"
                )

            session_token = login_response.get("token")

            # 2. Get exam paper

            client.sendall(encode_message({
                "type": "GET_PAPER"
            }))

            paper_response = receive_message(client)
            ensure_worker_active(cancel_event)

            if paper_response.get("type") != "PAPER":

                raise Exception("Could not retrieve exam paper")

            # 3. Simulate unexpected disconnection

            if disconnect_selected is None:
                disconnect_selected = (
                    random.random() < DISCONNECT_CHANCE
                )

            if disconnect_selected:

                print(
                    f"Client {student_id} simulating unexpected disconnection"
                )

                raise ConnectionError(
                    "Simulated unexpected client disconnection"
                )

            # 4. Initialize heartbeat tracking

            next_heartbeat = (
                time.monotonic() + HEARTBEAT_INTERVAL
            )

            heartbeat_sequence = 1
            heartbeat_count = 0

            # 5. Perform three auto-save operations

            for sequence in range(10, 13):

                if is_slow_client:
                    wait_for_worker(
                        SLOW_CLIENT_DELAY,
                        cancel_event
                    )

                ensure_worker_active(cancel_event)

                save_request = {
                    "type": "SAVE",
                    "question_id": 1,
                    "client_seq": sequence,
                    "answer": f"Test answer {sequence}",
                    "request_id": (
                        f"{student_id}-SAVE-{sequence}"
                    )
                }

                # Start measuring SAVE round-trip time

                save_start = time.perf_counter()

                client.sendall(encode_message(save_request))

                save_response = receive_message(client)
                ensure_worker_active(cancel_event)

                save_latency = (
                    time.perf_counter() - save_start
                )

                # Validate ACK before counting this measurement

                if (
                    save_response.get("type") != "ACK"
                    or save_response.get("sequence_number") != sequence
                ):

                    raise Exception(
                        f"Auto-save {sequence} was not acknowledged"
                    )

                # Store only acknowledged SAVE response times

                record_save_latency(result_record, save_latency)

                # 6. Wait and send heartbeat if due

                if sequence < 12:

                    (
                        next_heartbeat,
                        heartbeat_sequence,
                        heartbeat_count
                    ) = wait_with_heartbeats(
                        client,
                        AUTOSAVE_INTERVAL,
                        next_heartbeat,
                        heartbeat_sequence,
                        heartbeat_count,
                        cancel_event
                    )

            # 7. Synchronized submission experiment

            submit_latency = None

            if SUBMIT_SPIKE:

                if SUBMIT_BARRIER is None:
                    raise Exception(
                        "Submission barrier is not configured"
                    )

                # Wait until all clients have completed auto-saves

                SUBMIT_BARRIER.wait(timeout=30)
                ensure_worker_active(cancel_event)

                submit_start = time.perf_counter()

                submit_sequence = 1

                submit_request = {
                    "type": "SUBMIT",
                    "sequence_number": submit_sequence,
                    "request_id": f"{student_id}-SUBMIT-1"
                }

                client.sendall(encode_message(submit_request))

                submit_response = receive_message(client)
                ensure_worker_active(cancel_event)

                if (
                    submit_response.get("type") != "SUBMIT_ACK"
                    or submit_response.get("sequence_number") != submit_sequence
                ):

                    raise Exception(
                        f"Submission was not acknowledged: {submit_response}"
                    )

                submit_latency = (
                    time.perf_counter() - submit_start
                )

            else:

                # 8. Keep normal clients active with heartbeats

                (
                    next_heartbeat,
                    heartbeat_sequence,
                    heartbeat_count
                ) = wait_with_heartbeats(
                    client,
                    HEARTBEAT_INTERVAL + 1,
                    next_heartbeat,
                    heartbeat_sequence,
                    heartbeat_count,
                    cancel_event
                )

            if reconnect_and_resume_enabled:
                ensure_worker_active(cancel_event)
                client.close()
                resumed_client, _, _ = reconnect_and_resume(
                    client_number,
                    session_token,
                    student_id,
                    1,
                    "Test answer 12",
                    cancel_event
                )
                try:
                    ensure_worker_active(cancel_event)
                finally:
                    resumed_client.close()

            ensure_worker_active(cancel_event)

            elapsed = time.perf_counter() - start_time

            finish_client_result(result_record, {
                "status": "SUCCESS",
                "message": (
                    "Login, auto-saves and submission successful"
                    if SUBMIT_SPIKE
                    else "Login, auto-saves and heartbeats successful"
                ),
                "latency": elapsed,
                "elapsed_seconds": elapsed,
                "heartbeats": heartbeat_count,
                "submit_status": (
                    "SUCCESS" if SUBMIT_SPIKE else "NOT_REQUESTED"
                ),
                "submit_latency": submit_latency
            })

    except Exception as error:

        finish_client_result(result_record, {
            "status": "FAILED",
            "error": str(error),
            "elapsed_seconds": time.perf_counter() - start_time,
            "submit_status": (
                "FAILED" if SUBMIT_SPIKE else "NOT_REQUESTED"
            ),
            "submit_latency": None
        })


# ---------------- RUN LOAD TEST ----------------

def run_load_test(args):

    global HOST
    global PORT
    global SOURCE_IPS
    global TCP_NODELAY_ENABLED
    global NUMBER_OF_CLIENTS
    global BURST_SIZE
    global BURST_INTERVAL
    global AUTOSAVE_INTERVAL
    global HEARTBEAT_INTERVAL
    global DISCONNECT_CHANCE
    global SLOW_CLIENT_CHANCE
    global SLOW_CLIENT_DELAY
    global DEADLINE_SPIKE
    global DEADLINE_SPIKE_CLIENTS
    global SUBMIT_SPIKE
    global SUBMIT_BARRIER
    global CLIENT_PREFIX
    global CLIENT_START
    global CLIENT_PASSWORD

    run_id = getattr(args, "run_id", None) or uuid.uuid4().hex
    seed = getattr(args, "seed", None)
    results_json = getattr(args, "results_json", None)
    results_path = Path(results_json) if results_json is not None else None

    if results_path is not None and results_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing results file: {results_path}"
        )

    HOST = args.host
    PORT = args.port
    SOURCE_IPS = args.source_ips
    TCP_NODELAY_ENABLED = args.tcp_nodelay
    NUMBER_OF_CLIENTS = args.clients
    BURST_SIZE = args.burst_size
    BURST_INTERVAL = args.burst_interval
    AUTOSAVE_INTERVAL = args.autosave_interval
    HEARTBEAT_INTERVAL = args.heartbeat_interval
    DISCONNECT_CHANCE = args.disconnect_chance
    SLOW_CLIENT_CHANCE = args.slow_client_chance
    SLOW_CLIENT_DELAY = args.slow_client_delay
    DEADLINE_SPIKE = args.deadline_spike
    DEADLINE_SPIKE_CLIENTS = args.spike_clients
    SUBMIT_SPIKE = args.submit_spike
    CLIENT_PREFIX = args.client_prefix
    CLIENT_START = args.client_start
    CLIENT_PASSWORD = args.client_password

    with RESULT_LOCK:
        RESULTS.clear()

    threads = []

    # Every configured client participates in the submission barrier

    if SUBMIT_SPIKE:

        SUBMIT_BARRIER = threading.Barrier(
            NUMBER_OF_CLIENTS
        )

    else:

        SUBMIT_BARRIER = None

    print(
        f"Connecting to server: {HOST}:{PORT}"
    )

    if SOURCE_IPS:

        print(
            f"Configured source IPs: {', '.join(SOURCE_IPS)}"
        )

    else:

        print(
            "Source IP binding: Disabled (automatic selection)"
        )

    print(
        f"TCP_NODELAY: {TCP_NODELAY_ENABLED} "
        f"({'Disabled Nagle' if TCP_NODELAY_ENABLED else 'Enabled Nagle'})"
    )

    print(
        f"Student ID range: "
        f"{CLIENT_PREFIX}{CLIENT_START:03d} to "
        f"{CLIENT_PREFIX}{CLIENT_START + NUMBER_OF_CLIENTS - 1:03d}"
    )

    print(
        f"Starting load test with {NUMBER_OF_CLIENTS} clients..."
    )

    print(f"Experiment run ID: {run_id}")
    print(f"Random selection seed: {seed}")

    print(
        f"Random disconnection chance: {DISCONNECT_CHANCE * 100}%"
    )

    print(
        f"Slow client selection chance: {SLOW_CLIENT_CHANCE * 100}%"
    )

    print(
        f"Slow client delay: {SLOW_CLIENT_DELAY} seconds per auto-save"
    )

    scenario_assignments = select_client_scenarios(
        range(CLIENT_START, CLIENT_START + NUMBER_OF_CLIENTS),
        seed,
        SLOW_CLIENT_CHANCE,
        DISCONNECT_CHANCE
    )
    started_at_utc = datetime.now(timezone.utc).isoformat()
    overall_start = time.perf_counter()
    client_results = []
    cancel_event = threading.Event()

    def start_client(number):
        student_id = f"{CLIENT_PREFIX}{number:03d}"
        scenario = scenario_assignments[number]
        result_record = register_client_result(
            student_id,
            scenario["slow_client"],
            scenario["random_disconnect"]
        )
        client_results.append(result_record)

        thread = threading.Thread(
            target=exam_client,
            args=(
                number,
                result_record,
                cancel_event,
                scenario["random_disconnect"],
                getattr(args, "reconnect_and_resume", False)
            ),
            daemon=True
        )

        threads.append(thread)
        thread.start()

    if SUBMIT_SPIKE:

        print(
            f"Submission spike enabled: "
            f"{NUMBER_OF_CLIENTS} clients will submit together"
        )

    if DEADLINE_SPIKE:

        print(
            f"Deadline spike enabled: "
            f"{DEADLINE_SPIKE_CLIENTS} clients will start together"
        )

    # Start all submission clients together

    if SUBMIT_SPIKE:

        for number in range(
            CLIENT_START,
            CLIENT_START + NUMBER_OF_CLIENTS
        ):

            start_client(number)

    else:

        # Existing deadline-spike and normal burst behavior

        if DEADLINE_SPIKE:

            spike_count = min(
                DEADLINE_SPIKE_CLIENTS,
                NUMBER_OF_CLIENTS
            )

            print(
                f"Starting deadline spike: "
                f"{spike_count} clients together"
            )

            for number in range(
                CLIENT_START,
                CLIENT_START + spike_count
            ):

                start_client(number)

            remaining_clients = range(
                CLIENT_START + spike_count,
                CLIENT_START + NUMBER_OF_CLIENTS
            )

        else:

            remaining_clients = range(
                CLIENT_START,
                CLIENT_START + NUMBER_OF_CLIENTS
            )

        remaining_list = list(remaining_clients)

        for start in range(
            0,
            len(remaining_list),
            BURST_SIZE
        ):

            batch = remaining_list[start:start + BURST_SIZE]

            if not batch:
                continue

            print(
                f"Starting clients {batch[0]} to {batch[-1]}"
            )

            for number in batch:

                start_client(number)

            if start + BURST_SIZE < len(remaining_list):

                time.sleep(BURST_INTERVAL)

    # Wait for all clients with one bounded overall deadline.

    interrupted = False

    try:
        timed_out_threads = join_worker_threads(
            threads,
            timeout=WORKER_JOIN_TIMEOUT
        )
    except KeyboardInterrupt:
        interrupted = True
        timed_out_threads = [
            thread for thread in threads if thread.is_alive()
        ]

    if timed_out_threads:
        cancel_event.set()

        if SUBMIT_BARRIER is not None:
            SUBMIT_BARRIER.abort()

    timed_out_thread_ids = {id(thread) for thread in timed_out_threads}

    for thread, result_record in zip(threads, client_results):
        if id(thread) in timed_out_thread_ids:
            mark_client_timed_out(
                result_record,
                (
                    "Load test interrupted by user"
                    if interrupted
                    else (
                        f"Worker exceeded the "
                        f"{WORKER_JOIN_TIMEOUT:.3g}-second "
                        "overall deadline"
                    )
                )
            )

    if timed_out_threads:
        warning = (
            f"Load test interrupted; "
            f"{len(timed_out_threads)} worker thread(s) remain active"
            if interrupted
            else (
                f"{len(timed_out_threads)} worker thread(s) "
                f"did not finish within "
                f"{WORKER_JOIN_TIMEOUT:.3g} seconds"
            )
        )
        print(f"\nWARNING: {warning}")

    measurement_end = time.perf_counter()
    completed_at_utc = datetime.now(timezone.utc).isoformat()
    results_snapshot = snapshot_results()

    total_time = measurement_end - overall_start

    successful = [
        result for result in results_snapshot
        if result["status"] == "SUCCESS"
    ]

    failed = len(results_snapshot) - len(successful)

    slow_clients = sum(
        1 for result in results_snapshot
        if result.get("slow_client", False)
    )

    total_heartbeats = sum(
        result.get("heartbeats", 0)
        for result in successful
    )

    # Submission statistics

    submission_successful = sum(
        1 for result in results_snapshot
        if result.get("submit_status") == "SUCCESS"
    )

    submission_failed = sum(
        1 for result in results_snapshot
        if result.get("submit_status") == "FAILED"
    )

    submission_latencies = [
        result["submit_latency"]
        for result in results_snapshot
        if result.get("submit_latency") is not None
    ]

    # Collect SAVE measurements from successful and failed clients

    save_latencies = [
        latency
        for result in results_snapshot
        for latency in result.get("save_latencies", [])
    ]

    # Display failed clients

    print("\n========== FAILED CLIENT DETAILS ==========")

    for result in results_snapshot:

        if result["status"] != "SUCCESS":

            print(
                "Client:", result["client"],
                "| Status:", result["status"],
                "| Message:", result.get(
                    "message",
                    result.get("error", "Unknown")
                )
            )

    print("===========================================")

    # Display load test results

    print("\n========== LOAD TEST RESULTS ==========")

    print("Total clients:", len(results_snapshot))

    print("Successful clients:", len(successful))

    print("Failed clients:", failed)

    print("Slow clients selected:", slow_clients)

    print(
        "Total acknowledged heartbeats:",
        total_heartbeats
    )

    print(
        "Total test time:",
        round(total_time, 4),
        "seconds"
    )

    if successful:

        latencies = [
            result["latency"]
            for result in successful
        ]

        print(
            "Average client latency:",
            round(statistics.mean(latencies), 4),
            "seconds"
        )

        print(
            "Maximum client latency:",
            round(max(latencies), 4),
            "seconds"
        )

    # SAVE response-time statistics

    print("\n========== SAVE LATENCY RESULTS ==========")

    print(
        "Acknowledged SAVE operations:",
        len(save_latencies)
    )

    if save_latencies:

        print(
            "Mean SAVE response time:",
            round(statistics.mean(save_latencies), 6),
            "seconds"
        )

        print(
            "p50 SAVE response time:",
            round(
                calculate_percentile(save_latencies, 0.50),
                6
            ),
            "seconds"
        )

        print(
            "p95 SAVE response time:",
            round(
                calculate_percentile(save_latencies, 0.95),
                6
            ),
            "seconds"
        )

        print(
            "Sample standard deviation of SAVE response time:",
            (
                round(statistics.stdev(save_latencies), 6)
                if len(save_latencies) >= 2
                else "Insufficient samples"
            ),
            "seconds"
        )

        print(
            "p99 SAVE response time:",
            round(
                calculate_percentile(save_latencies, 0.99),
                6
            ),
            "seconds"
        )

        print(
            "Maximum SAVE response time:",
            round(max(save_latencies), 6),
            "seconds"
        )

    else:

        print("No acknowledged SAVE measurements available.")

    print("==========================================")

    # Submission spike statistics

    if SUBMIT_SPIKE:

        print("\n========== SUBMISSION SPIKE RESULTS ==========")

        print(
            "Submission ACKs:",
            submission_successful
        )

        print(
            "Failed submissions:",
            submission_failed
        )

        if submission_latencies:

            print(
                "Average submission response time:",
                round(
                    statistics.mean(submission_latencies),
                    4
                ),
                "seconds"
            )

            print(
                "Maximum submission response time:",
                round(
                    max(submission_latencies),
                    4
                ),
                "seconds"
            )

        print("==============================================")

    print("=======================================")

    report = build_experiment_report(
        run_id,
        seed,
        args,
        results_snapshot,
        total_time,
        started_at_utc,
        completed_at_utc
    )

    print(
        "Jain's SAVE ACK throughput fairness index:",
        report["summary"][
            "jains_save_ack_throughput_fairness_index"
        ]
    )

    if results_path is not None:
        export_experiment_json(report, results_path)
        print(f"Experiment results exported to: {results_path}")

    return report

# ---------------- MAIN ----------------

if __name__ == "__main__":

    arguments = configure_arguments()

    run_load_test(arguments)
