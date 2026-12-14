
import socket
import time
import threading
import statistics
import random
import argparse
import ipaddress
from protocol import encode_message, receive_message


HOST = "127.0.0.1"
PORT = 5000

SOURCE_IPS = []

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

CLIENT_PREFIX = "LOAD"
CLIENT_START = 1

RESULTS = []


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
        "--client-prefix",
        type=str,
        default=CLIENT_PREFIX,
        help="Prefix for generated student IDs"
    )

    parser.add_argument(
        "--client-start",
        type=int,
        default=CLIENT_START,
        help="Starting client number"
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

    args = parser.parse_args()

    # Validate server and client identification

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
    if not args.client_prefix.strip():
        parser.error("--client-prefix cannot be empty")

    if args.client_start < 1:
        parser.error("--client-start must be at least 1")

    if args.clients < 1:
        parser.error("--clients must be at least 1")

    if args.client_start + args.clients - 1 > 999:
        parser.error("Client numbering must not exceed 999")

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
        raise Exception("Heartbeat was not acknowledged")

    return 1


# ---------------- PERIODIC HEARTBEAT SCHEDULER ----------------

def wait_with_heartbeats(
    client,
    wait_seconds,
    next_heartbeat,
    heartbeat_sequence,
    heartbeat_count
):

    wait_end = time.monotonic() + wait_seconds

    while time.monotonic() < wait_end:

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

        time.sleep(min(0.1, max(0, remaining)))

    return (
        next_heartbeat,
        heartbeat_sequence,
        heartbeat_count
    )


# ---------------- EXAM CLIENT ----------------
def create_client_connection(client_number):

    # Preserve the original behavior if no source IP is configured.
    if not SOURCE_IPS:
        return socket.create_connection(
            (HOST, PORT),
            timeout=10
        )

    # Select a source IP in round-robin order.
    index = (client_number - CLIENT_START) % len(SOURCE_IPS)
    source_ip = SOURCE_IPS[index]

    client = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    try:
        client.settimeout(10)

        # Bind only to an IP assigned to this computer.
        client.bind((source_ip, 0))

        client.connect((HOST, PORT))

        return client

    except Exception:
        client.close()
        raise
def exam_client(client_number):

    start_time = time.perf_counter()

    student_id = f"{CLIENT_PREFIX}{client_number:03d}"

    is_slow_client = (
        random.random() < SLOW_CLIENT_CHANCE
    )

    if is_slow_client:

        print(
            f"Client {student_id} selected as a slow client"
        )

    try:

        with create_client_connection(client_number) as client:

            client.settimeout(10)

            # 1. Login

            login_request = {
                "type": "LOGIN",
                "student_id": student_id,
                "password": "LoadTest#2026"
            }

            client.sendall(encode_message(login_request))

            login_response = receive_message(client)

            if login_response.get("type") != "LOGIN_ACK":

                raise Exception(
                    f"Login failed: {login_response.get('message', login_response)}"
                )

            # 2. Get exam paper

            client.sendall(encode_message({
                "type": "GET_PAPER"
            }))

            paper_response = receive_message(client)

            if paper_response.get("type") != "PAPER":

                raise Exception("Could not retrieve exam paper")

            # 3. Simulate unexpected disconnection

            if random.random() < DISCONNECT_CHANCE:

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

                    time.sleep(SLOW_CLIENT_DELAY)

                save_request = {
                    "type": "SAVE",
                    "question_id": 1,
                    "client_seq": sequence,
                    "answer": f"Test answer {sequence}",
                    "request_id": (
                        f"{student_id}-SAVE-{sequence}"
                    )
                }

                client.sendall(encode_message(save_request))

                save_response = receive_message(client)

                if (
                    save_response.get("type") != "ACK"
                    or save_response.get("sequence_number") != sequence
                ):

                    raise Exception(
                        f"Auto-save {sequence} was not acknowledged"
                    )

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
                        heartbeat_count
                    )

            # 7. Keep connection active for periodic heartbeats

            (
                next_heartbeat,
                heartbeat_sequence,
                heartbeat_count
            ) = wait_with_heartbeats(
                client,
                HEARTBEAT_INTERVAL + 1,
                next_heartbeat,
                heartbeat_sequence,
                heartbeat_count
            )

            elapsed = time.perf_counter() - start_time

            RESULTS.append({
                "client": student_id,
                "status": "SUCCESS",
                "message": "Login, auto-saves and heartbeats successful",
                "latency": elapsed,
                "heartbeats": heartbeat_count,
                "slow_client": is_slow_client
            })

    except Exception as error:

        RESULTS.append({
            "client": student_id,
            "status": "FAILED",
            "error": str(error),
            "slow_client": is_slow_client
        })


# ---------------- RUN LOAD TEST ----------------

def run_load_test(args):

    global HOST
    global PORT
    global SOURCE_IPS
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
    global CLIENT_PREFIX
    global CLIENT_START

    HOST = args.host
    PORT = args.port
    SOURCE_IPS = args.source_ips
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
    CLIENT_PREFIX = args.client_prefix
    CLIENT_START = args.client_start

    RESULTS.clear()

    threads = []

    print(
        f"Connecting to server: {HOST}:{PORT}"
    )
    if SOURCE_IPS:
     print(
        f"Configured source IPs: {', '.join(SOURCE_IPS)}"
    )
    else:
     print("Source IP binding: Disabled (automatic selection)")
    print(
        f"Student ID range: "
        f"{CLIENT_PREFIX}{CLIENT_START:03d} to "
        f"{CLIENT_PREFIX}{CLIENT_START + NUMBER_OF_CLIENTS - 1:03d}"
    )

    print(
        f"Starting load test with {NUMBER_OF_CLIENTS} clients..."
    )

    print(
        f"Random disconnection chance: {DISCONNECT_CHANCE * 100}%"
    )

    print(
        f"Slow client selection chance: {SLOW_CLIENT_CHANCE * 100}%"
    )

    print(
        f"Slow client delay: {SLOW_CLIENT_DELAY} seconds per auto-save"
    )

    overall_start = time.perf_counter()

    if DEADLINE_SPIKE:

        print(
            f"Deadline spike enabled: "
            f"{DEADLINE_SPIKE_CLIENTS} clients will start together"
        )

    # Start clients in arrival bursts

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

            thread = threading.Thread(
                target=exam_client,
                args=(number,)
            )

            threads.append(thread)
            thread.start()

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

            thread = threading.Thread(
                target=exam_client,
                args=(number,)
            )

            threads.append(thread)
            thread.start()

        if start + BURST_SIZE < len(remaining_list):

            time.sleep(BURST_INTERVAL)

    # Wait for all clients

    for thread in threads:

        thread.join()

    total_time = time.perf_counter() - overall_start

    successful = [
        result for result in RESULTS
        if result["status"] == "SUCCESS"
    ]

    failed = len(RESULTS) - len(successful)

    slow_clients = sum(
        1 for result in RESULTS
        if result.get("slow_client", False)
    )

    total_heartbeats = sum(
        result.get("heartbeats", 0)
        for result in successful
    )

    # Display failed clients

    print("\n========== FAILED CLIENT DETAILS ==========")

    for result in RESULTS:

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

    print("Total clients:", len(RESULTS))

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

    print("=======================================")


# ---------------- MAIN ----------------

if __name__ == "__main__":

    arguments = configure_arguments()

    run_load_test(arguments)
