# Online Exam Server

A Python TCP exam-server prototype with threaded and asyncio implementations, SQLite-backed exam state, and a configurable TCP load generator.

## Architecture

- `protocol.py` frames JSON messages for TCP streams.
- `server_threaded.py` handles each accepted connection with `socketserver.ThreadingMixIn`. It listens on `0.0.0.0:5000`.
- `server_async.py` handles connections with `asyncio`; synchronous SQLite work is sent to worker threads with `asyncio.to_thread`. It listens on `127.0.0.1:5001` by default, so it is reachable only from the local machine unless the bind address is deliberately changed.
- `session.py` creates, validates, and resumes student sessions.
- `store.py` provides SQLite connections and transactions. The database path is the project-root `exam_server.db`.
- `limits.py` contains connection, in-flight request, and per-client rate limiters. The asyncio server also has a bounded waiting queue.
- `metrics.py` records connection/request counts, errors, queue length, and request latency summaries; each server displays its metrics at shutdown.
- `loadgen/loadgen.py` is an opt-in client load generator. Its default target is the threaded server at `127.0.0.1:5000`.
- `labnet/` contains scripts for creating an isolated two-namespace Linux network and applying configurable network delay and packet loss.

The two servers share the same database file by default. Do not run them against the same SQLite database for production use; this prototype has not been validated as a production deployment.

## TCP application protocol

Each message is a four-byte unsigned, network-byte-order length followed by a UTF-8 JSON object. The payload must be between 1 byte and 1 MiB. TCP reads can be fragmented, so clients must read the complete header and body rather than treating one `recv` as one message.

Requests use a `type` property:

| Type | Purpose and principal fields |
| --- | --- |
| `LOGIN` | Authenticate with `student_id` and `password`. |
| `RESUME` | Restore a session with its `token`. |
| `GET_PAPER` | Retrieve exam questions after login or resume. |
| `SAVE` | Save an answer with `question_id`, positive `client_seq`, `answer`, and unique `request_id`. |
| `HEARTBEAT` | Keep a session connection active; may include `sequence_number`. |
| `SUBMIT` | Submit the exam; requires a `request_id` and may include `sequence_number`. |

Replies include `LOGIN_ACK` (with a session token), `RESUME_ACK` (with saved answers and submission status), `PAPER`, `ACK` (save/heartbeat acknowledgement), `SUBMIT_ACK`, or `ERROR`. Replies normally include `remaining_time`. The exam deadline is set to one hour after the server module starts; it is not persisted across restarts.

## Sessions, retry safety, and storage

- A successful login creates a URL-safe token; only its SHA-256 hash is stored in SQLite. The default lifetime is 120 minutes, and a new login replaces the student's prior active session.
- `RESUME` validates the token and returns the student's saved answers and whether the exam has been submitted.
- Answers are keyed by student and question. A `SAVE` with a sequence number no greater than the stored sequence is rejected as stale.
- `SAVE` and `SUBMIT` use `(student_id, request_id)` records to replay the prior response for a repeated request ID. Clients should use a stable, unique request ID when retrying the same operation.
- SQLite is configured for WAL mode and `synchronous=FULL`. A `SAVE` response is returned after its transaction commits, and submitted exams reject later saves.
- `store.py` creates tables but does not create student accounts or exam questions. The supplied database must contain valid students and questions before useful exams can be taken.

## Limits, timeouts, and metrics

Current defaults in `limits.py`:

| Setting | Value |
| --- | ---: |
| Maximum active connections | 2,000 |
| Maximum in-flight requests | 500 |
| Read timeout | 30 seconds |
| Initial idle timeout | 120 seconds |
| Per-client request rate | 10 requests/second |

The threaded server rejects requests when all 500 processing slots are occupied. The asyncio server allows up to 200 waiting requests, each waiting at most 5 seconds for a processing slot. Both servers use a listen backlog of 128 and enable TCP keep-alive and `TCP_NODELAY` when possible. The configured connection maximum is a limit, not a measured capacity result.

Metrics are printed when a server shuts down normally. They include connection totals/active/rejected counts, request success/failure/error counts, queue statistics, and average/maximum latency; `metrics.py` also calculates approximate bucket-based p95/p99 latency.

## Load generator

`loadgen/loadgen.py` provides concurrent simulated clients, staggered bursts, auto-saves and heartbeats, optional seeded slow-client and disconnect selection, optional source IPv4 binding, and a `TCP_NODELAY` toggle. It also supports synchronized deadline-arrival or submission-spike scenarios, per-client/run summaries, SAVE acknowledgement latency statistics, reproducible seeds, run IDs, and JSON result export that refuses to overwrite an existing file.

The generator requires a running server and matching student accounts. `create_load_students.py` can add `LOAD001`–`LOAD050` accounts using its built-in demo password, but it writes to the project database; inspect/back up the database before choosing to run it. Do not run this or the load generator as part of routine tests.

## Isolated network-emulation lab

The `labnet/` directory contains three scripts:

- `setup.sh` creates two Linux network namespaces connected through a virtual Ethernet pair.
- `apply_netem.sh` applies configurable network delay and packet loss to both virtual interfaces.
- `cleanup.sh` removes the temporary namespaces and virtual network.

The lab uses these addresses:

| Component | Address |
| --- | --- |
| Client namespace (`cn-client`) | `10.20.0.1/24` |
| Server namespace (`cn-server`) | `10.20.0.2/24` |

The lab requires Linux or WSL2 with network namespace support, `ip`, `tc`, `ping`, and `sudo` privileges.

From the project root in a Linux/WSL terminal, create the isolated network:

```bash
sudo bash labnet/setup.sh
```

Test connectivity:

```bash
sudo ip netns exec cn-client ping -c 4 10.20.0.2
```

Apply 50 ms delay and 0% packet loss:

```bash
sudo bash labnet/apply_netem.sh 50 0
```

The delay and packet-loss settings are applied to both virtual interfaces, so the configured delay affects traffic in both directions.

To restore normal network conditions:

```bash
sudo bash labnet/apply_netem.sh 0 0
```

Remove the temporary lab network:

```bash
sudo bash labnet/cleanup.sh
```

### Recorded network-emulation demonstration

| Configuration | Average RTT | Packet loss |
| --- | ---: | ---: |
| Baseline | 0.098 ms | 0% |
| 50 ms delay per direction | 100.471 ms | 0% |

The delayed test produced an average round-trip time of approximately 100 ms, consistent with the 50 ms delay applied in each direction. These figures represent one small test run, not a five-repetition statistical benchmark or a full server-capacity experiment.

## Windows PowerShell setup and commands

Run commands from the project directory:

```powershell
Set-Location 'D:\Hina\Semester 4\Computer Networks\Online Exam Server'
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install pytest pytest-asyncio
```

Use Python 3.9 or newer (`server_async.py` uses `asyncio.to_thread`). Runtime server code otherwise uses only the Python standard library. `pytest` and `pytest-asyncio` are needed for tests. There is no dependency manifest in the current project.

The servers use the existing `exam_server.db`. If setting up a new database, `python .\store.py` creates the schema only; it does not add students or questions. Do not use that command against a database you need to preserve without first backing it up.

Start one server in its own PowerShell window:

```powershell
# Threaded server: 0.0.0.0:5000
python .\server_threaded.py

# Or, in a separate run instead: asyncio server: 127.0.0.1:5001
python .\server_async.py
```

Stop a manually started server with `Ctrl+C`. The root-level `test_client.py`, `test_async_client.py`, and `test_async_login.py` are server-dependent manual clients, not offline tests; they expect a server and suitable records in the database. `test_async_login.py` performs a network connection at import time, so do not include root-level `test_*.py` files in an offline pytest discovery command.

For an explicitly requested load-generator run, first ensure question 1 and enough matching accounts exist. The following account-preparation command writes to `exam_server.db`; use a disposable or backed-up database, and run it only when needed:

```powershell
python .\create_load_students.py
```

With the threaded server running in another window, a small five-client run is:

```powershell
python .\loadgen\loadgen.py --clients 5 --disconnect-chance 0 --slow-client-chance 0
```

This uses the generator's default `LOAD` IDs/password, connects to `127.0.0.1:5000`, and saves answers. It is an opt-in experiment, not part of `run_all.sh`.

To run the complete automated test suite and Python syntax check:

```powershell
# Requires Git Bash on PATH, with its Python able to import pytest and pytest-asyncio.
bash .\run_all.sh
```

`run_all.sh` runs all 42 currently collected tests, then checks Python files with the AST parser. Three integration tests start temporary localhost test servers: the async connection-limit test, threaded connection-limit test, and crash/restart durability test. The script does not start the production exam servers or the load generator. It uses `python`, falling back to `python3`; set `PYTHON` to an interpreter path if needed. If PowerShell's `bash` command launches WSL rather than Git Bash, WSL needs its own Python and pytest dependencies; the Windows `.venv` is not used by WSL.

The equivalent full-suite command in the activated PowerShell virtual environment is:

```powershell
python -m pytest -q .\tests
```

## Saved experiment output and screenshots

Available text output in `results/`:

- `async_baseline_5.txt` and `async_clean_20.txt`
- `threaded_baseline_5.txt`, `threaded_baseline_20.txt`, and `threaded_clean_20.txt`
- `async_server_metrics.txt` and `threaded_server_metrics.txt`

The saved client summaries include 5-client and 20-client runs. For example, the archived `threaded_baseline_20.txt` reports 16 successful and 4 failed clients, with the recorded failures identified as simulated disconnects; `threaded_clean_20.txt` reports 20 successful clients. The archived `async_clean_20.txt` reports 20 successful clients. These are historical outputs, not a benchmark guarantee or a controlled capacity claim. The two server metric files describe their respective recorded server runs.

Additional TCP_NODELAY output files are `tcp_nodelay_0_output.txt` and `tcp_nodelay_1_output.txt`.

Screenshots are grouped as follows:

- `E3_Screenshots/`: `E3_03_Nagle_Enabled.PNG`, `E3_04_Nagle_Disabled.PNG`, `E3_05_MultiClient_Nagle_Disabled.PNG`, `E3_06_MultiClient_Nagle_Enabled.PNG`.
- `F10_Screenshots/`: `E3_01_Three_Client_Submit_Test.PNG`, `E3_02_Database_Submission_Verification.PNG`, `F10_01_Valid_Source_IP.PNG`, `F10_02_Invalid_IP.PNG`, `F10_03_Duplicate_IP.PNG`, `F10_04_IPv6_Rejection.PNG`, `F10_05_Automatic_Selection.PNG`, `F10_06_Code_Integration.PNG`, `F10_07_Regression_Tests.PNG`.
- `F11_Screenshots/`: `Crash_Restart_Durability_Test_Passed.PNG`, `Full_Test_Suite_42_Passed.PNG`, `Full_Test_Suite_42_Passed_December 13.PNG`, `Pytest_38_Tests_Collected.PNG`, `Pytest_38_Tests_Passed.PNG`.
- `tests/` also contains `pytest_20_passed.PNG` and `pytest_20_passed_Dec03.PNG`.

These filenames document which evidence files are present; they do not independently establish a result beyond the contents visible in each file.

## Limitations and evidence gaps

- `MAX_CONNECTIONS = 2000` is a configured ceiling only. There is no supplied 2,000-client run, so 2,000-client capacity is not demonstrated.
- No CPU/RAM measurements or packet-capture files are included in the inspected project structure.
- `experiments/` contains no experiment files. The separate `labnet/` directory provides scripts for an isolated two-namespace network with configurable delay and packet loss. Its recorded test is a small network-emulation demonstration, not a full capacity or scalability benchmark.
- The recorded network-emulation demonstration is one test run; it does not provide five-repetition statistical results.
- Saved load outputs and screenshots do not establish controlled hardware, operating-system, network, or repeatability conditions. Do not treat them as reproducible benchmarking evidence without those details.
- The database file is part of the project state; setup/load-account helper scripts can modify it.
- The threaded server binds to all IPv4 interfaces without transport encryption. The asyncio server binds to loopback by default. This is a coursework prototype, not a hardened public exam service.
- The one-hour deadline is process-relative, and several server limits are fixed in source rather than configured externally.