# D4 – Final Technical Report: Transport-Layer Design, Load Testing, and Hardening of a Scalable Online-Exam Server

> **Draft Status & Pending Confirmation:** Technical sections, code references, test results, analytical calculations, and recorded measurements are 100% verified from the project codebase and saved logs. Please insert Group Member names/roll numbers, course details, and paste captured screenshot figures before exporting to PDF (`12–15 pages`).

---

## 1. Problem Analysis and Stakeholder Requirements

Timed online university examinations impose simultaneous transport-layer, persistence, and security pressures on a single-server architecture. During a 2,000-student mid-term examination, students connect across heterogeneous access networks: campus computer laboratories sharing one public IPv4 address through Network Address Translation (NAT), residential broadband links, and high-latency, lossy mobile data connections.

### 1.1 Operational Traffic Phases
1. **Start-of-exam burst:** Students authenticate concurrently within 10–60 seconds, creating a burst of TCP 3-way handshakes and computationally expensive password-hash verifications.
2. **Steady state:** Authenticated sessions remain open for the exam duration (1 hour configured), sending periodic `SAVE` updates (~30 s interval in production; 2 s in load tests) and `HEARTBEAT` messages.
3. **Mid-exam disconnections:** Mobile and unstable links experience connection drops; students reconnect and must recover their session and every previously acknowledged answer.
4. **Deadline spike:** Many students issue `SUBMIT` requests within the final 5 seconds, creating a synchronized write surge.
5. **Hostile or accidental overload:** Slow clients holding sockets open, high-rate client retries, or connection floods can exhaust file descriptors, worker threads, or database locks.

### 1.2 Stakeholder-Requirement Matrix and Conflicts

| Stakeholder | Core Need | Conflict Addressed in Design |
|---|---|---|
| **Students** | Low login latency, zero lost acknowledged answers, tolerance for brief dropouts | Short idle timeouts and strict per-IP rate limits disconnect legitimate users; resolved via `IDLE_TIMEOUT = 120 s`, `READ_TIMEOUT = 30 s`, token `RESUME`, and idempotent retries. |
| **Invigilators / Exam Cell** | Authoritative server timer, reliable final submission, tamper-free post-submit state | Durable disk commits (`PRAGMA synchronous = FULL`) add per-request write latency; accepted as necessary for zero answer loss. |
| **IT Security** | Protection against slow-client exhaustion, credential brute-forcing, and abuse | Per-IP throttling blocks shared campus NAT labs; resolved by switching the rate-limiter key from client IP (pre-login) to `student_id` (post-login/resume). |
| **Network Administrators** | Prevent uplink saturation, buffer bloat, and `TIME_WAIT` port exhaustion | One persistent TCP connection per student avoids per-request 3-way handshakes and reduces `TIME_WAIT` churn. |
| **University Management** | Runs on modest commodity hardware without cloud over-provisioning | Event-driven `asyncio` (`server_async.py`) eliminates per-connection thread stack overhead compared to `server_threaded.py`. |
| **Helpdesk** | Clear error reporting and diagnosable server state | Standardized `ERROR` JSON responses and `ServerMetrics` shutdown summaries provide transparent diagnostics. |

---

## 2. Background on Transport-Layer Mechanisms

1. **TCP Connection Management and State Machine (RFC 9293):** TCP establishes connections via a 3-way handshake (`SYN`, `SYN-ACK`, `ACK`) using two kernel queues on the listening socket: the half-open `SYN_RECV` queue (`tcp_max_syn_backlog`) and the completed accept queue (`min(listen(backlog), net.core.somaxconn)`). Connection teardown enters `TIME_WAIT` (`2 * MSL`, typically 60 s on Linux) on the side that sends the initial `FIN` (active close) to prevent delayed duplicate segments from corrupting subsequent connections on the same 4-tuple.
2. **Retransmission Timeout (RTO) and SYN Backoff (RFC 6298):** When an initial `SYN` or `SYN-ACK` is dropped, the client retransmits using exponential backoff starting from a 1-second initial RTO, producing cumulative connection setup delays at approximately `1 s`, `3 s`, `7 s`, `15 s`, and `31 s`.
3. **Nagle's Algorithm and Delayed ACK (RFC 9293 / RFC 1122):** Nagle's algorithm coalesces small outgoing writes while an unacknowledged segment is in flight. Combined with receiver-side delayed ACKs (typically 40–200 ms), request-response protocols sending small framed messages can incur artificial round-trip stalls unless `TCP_NODELAY` disables Nagle.
4. **TCP Keep-Alive vs. Application Heartbeats (RFC 1122):** Kernel `SO_KEEPALIVE` detects dead peers only after long default idle thresholds (commonly 7,200 s idle + 9 probes at 75 s = 7,875 s on Linux, or 7,210 s on Windows) unless explicitly tuned per socket. Application-level `HEARTBEAT` frames operate over shorter intervals, traverse NAT state tables actively, and validate application-layer responsiveness.
5. **Congestion Control and Flow Control (RFC 5681):** TCP limits in-flight data to `min(cwnd, rwnd)`. Packet loss on mobile links shrinks `cwnd` and triggers retransmissions or RTO backoff, increasing tail latency during larger `PAPER` downloads.
6. **SYN Flood Mitigations (RFC 4987):** Under half-open connection floods, SYN cookies avoid allocating `SYN_RECV` queue state until the final `ACK` completes the handshake, protecting the accept queue for legitimate clients within an isolated testbed.

---

## 3. System and Protocol Design

### 3.1 Software Architecture

The system is organized into modular Python components:

```
+-------------------------------------------------------------------+
| Load Generator (loadgen/loadgen.py) / Exam Clients                |
+---------------------------------+---------------------------------+
                                  | TCP (4-byte big-endian length + JSON)
        +-------------------------+-------------------------+
        v                                                   v
+-----------------------------+               +-----------------------------+
| V1: server_threaded.py      |               | V3: server_async.py         |
| ThreadingMixIn (:5000)      |               | asyncio + to_thread (:5001) |
+--------------+--------------+               +--------------+--------------+
               |                                             |
               +----------------------+----------------------+
                                      v
                 +---------------------------------------+
                 | limits.py & metrics.py                |
                 | ConnectionLimiter, RequestLimiter /   |
                 | AsyncRequestLimiter, RateLimiter,     |
                 | ServerMetrics                         |
                 +--------------------+------------------+
                                      v
                 +---------------------------------------+
                 | session.py & store.py                 |
                 | Tokens (SHA-256), PBKDF2-HMAC-SHA256, |
                 | SQLite WAL (synchronous=FULL)         |
                 +---------------------------------------+
```

### 3.2 Message Framing and Application Protocol (`protocol.py`)

TCP is an unstructured byte stream; a single `recv()` call may return a partial header, partial JSON body, or multiple concatenated messages. Every message is framed as:
- **4-byte unsigned network-byte-order integer (`!I`)** specifying payload byte length.
- **UTF-8 JSON object** between `1 byte` and `1 MiB` (`MAX_MESSAGE_SIZE = 1,048,576`).

Invalid lengths (`0` or `> 1 MiB`) raise `ValueError`; premature EOF during `receive_exactly()` raises `ConnectionError`.

Supported client-to-server requests and authoritative responses:

| Request `type` | Key Request Fields | Server Reply `type` | Key Reply Fields |
|---|---|---|---|
| `LOGIN` | `student_id`, `password` | `LOGIN_ACK` / `ERROR` | `student_id`, `token`, `remaining_time` |
| `RESUME` | `token` | `RESUME_ACK` / `ERROR` | `student_id`, `answers[]`, `submitted`, `remaining_time` |
| `GET_PAPER` | *(authenticated)* | `PAPER` / `ERROR` | `questions[]`, `remaining_time` |
| `SAVE` | `question_id`, `client_seq >= 1`, `answer`, `request_id` | `ACK` / `ERROR` | `sequence_number`, `question_id`, `remaining_time` |
| `HEARTBEAT` | `sequence_number` | `ACK` / `ERROR` | `sequence_number`, `remaining_time` |
| `SUBMIT` | `request_id`, optional `sequence_number` | `SUBMIT_ACK` / `ERROR` | `sequence_number`, `remaining_time` |

Every reply carries `remaining_time = max(0, int(EXAM_DEADLINE - time.time()))`, ensuring the server clock remains authoritative.

### 3.3 Protocol Sequence and State Flow

```mermaid
sequenceDiagram
    participant C as Student Client
    participant S as Exam Server (Threaded / Async)
    participant DB as SQLite WAL (store.py)

    C->>S: LOGIN (student_id, password)
    S->>DB: Verify PBKDF2-HMAC-SHA256 + UPSERT session hash
    DB-->>S: Commit OK
    S-->>C: LOGIN_ACK (token, remaining_time)

    C->>S: GET_PAPER
    S->>DB: SELECT questions ORDER BY question_id
    S-->>C: PAPER (questions, remaining_time)

    C->>S: SAVE (q_id=1, seq=1, ans="A", req_id)
    S->>DB: Check submitted & processed_requests & seq -> UPSERT answers + INSERT processed_requests
    DB-->>S: COMMIT (synchronous=FULL)
    S-->>C: ACK (seq=1, remaining_time)

    Note over C,S: Network drop occurs; client reconnects on new TCP socket
    C->>S: RESUME (token)
    S->>DB: Validate SHA-256(token) + fetch answers & submission status
    S-->>C: RESUME_ACK (answers, submitted=false, remaining_time)

    C->>S: SUBMIT (req_id)
    S->>DB: INSERT OR IGNORE submissions + INSERT processed_requests
    DB-->>S: COMMIT
    S-->>C: SUBMIT_ACK (remaining_time)
```

### 3.4 Idempotency, Resume, and Durability Rationale
- **Idempotency (`processed_requests` + `client_seq`):** Before modifying answers, `save_answer()` verifies within a single transaction that: (1) the student has not already submitted (`submissions`), (2) `(student_id, request_id)` is not already in `processed_requests` (if present, the exact stored `response_json` is replayed), and (3) `client_seq > existing.client_seq` (stale or out-of-order saves are rejected without overwriting newer data). `submit_exam()` similarly deduplicates on `(student_id, request_id)` and uses `INSERT OR IGNORE INTO submissions`.
- **Durability Policy (`store.py`):** SQLite runs with `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = FULL`, and `PRAGMA foreign_keys = ON`. We chose **per-save synchronous commit** rather than periodic group commit so that an `ACK` is transmitted to the student *only after* `database_session()` commits durably to the WAL/database file. This guarantees zero lost acknowledged answers across client disconnects and server crashes (`test_crash_restart_durability.py`), trading higher write latency for strict persistence.

---

## 4. Implementation and Testing Approach

### 4.1 Concurrency Models Compared
- **V1 – Thread-per-connection (`server_threaded.py`):** Subclasses `socketserver.ThreadingMixIn` and `socketserver.TCPServer` (`daemon_threads = True`, `allow_reuse_address = True`, `request_queue_size = 128`), bound to `0.0.0.0:5000`. Each client socket occupies a dedicated OS thread calling `receive_threaded_message()` (switching socket timeout between `IDLE_TIMEOUT = 120 s` on the first header byte and `READ_TIMEOUT = 30 s` for remaining bytes). Under `MAX_IN_FLIGHT_REQUESTS = 500`, `RequestLimiter` uses a non-blocking `BoundedSemaphore`: excess concurrent requests are immediately rejected with `"Server busy. Retry shortly."`.
- **V3 – Event-driven (`server_async.py`):** Built on `asyncio.start_server(..., backlog=128)` bound to `127.0.0.1:5001` by default. Socket I/O (`receive_message`, `send_response`) executes on a single event loop with `asyncio.wait_for(..., IDLE_TIMEOUT / READ_TIMEOUT)`, while blocking SQLite transactions and PBKDF2 hashing run in worker threads via `asyncio.to_thread()`. `AsyncRequestLimiter` provides `500` active slots plus a bounded waiting queue (`MAX_WAITING_REQUESTS = 200`, `REQUEST_QUEUE_TIMEOUT = 5 s`), absorbing micro-bursts before rejecting.

### 4.2 Limits, Timeouts, and Metrics (`limits.py`, `metrics.py`)
- `ConnectionLimiter(2000)`: Bounds simultaneous TCP sockets in both servers.
- `RateLimiter(10)`: Sliding 1-second window keyed by IP before login/resume and by `student_id` afterward, periodically pruning stale keys (`RATE_LIMITER_CLEANUP_INTERVAL = 60 s`).
- `ServerMetrics`: Thread-safe counters for total/active/rejected connections, total/successful/failed requests, total errors, queue depth/max depth, average/max latency, and power-of-two bucketed p95/p99 latency summaries.

### 4.3 Automated Verification Suite
All automated tests in `tests/` use `conftest.py` to redirect `store.DATABASE` to an isolated `tmp_path` SQLite file so `exam_server.db` is never modified. After adding end-to-end server parity/auth tests and analysis script tests, all **63 tests** pass (`pytest -q tests`):
- Protocol framing, partial reads, invalid lengths, invalid JSON (`test_protocol.py`).
- Session lifecycle, SHA-256 token lookup, expiry (`test_session.py`).
- Connection/request/rate limiters and stale-key cleanup (`test_limits.py`), plus async/threaded connection limits, queue timeouts, and idle/read timeouts (`test_async_connection_limit.py`, `test_async_request_queue.py`, `test_threaded_connection_limit.py`, `test_threaded_timeout.py`).
- Durable ACK after commit on both servers, idempotent `SAVE`/`SUBMIT`, stale sequence rejection, and full subprocess kill/restart recovery (`test_durable_ack.py`, `test_durable_ack_threaded.py`, `test_idempotency.py`, `test_crash_restart_durability.py`).
- Full lifecycle parity (`LOGIN`, `GET_PAPER`, `SAVE`, `HEARTBEAT`, `RESUME`, `SUBMIT`, post-submit rejection), NAT-aware per-student rate isolation, and threaded busy rejection (`test_server_parity_and_auth.py`).
- Load generator reliability, seeded scenarios, JSON export safety, bounded thread join, reconnect/resume (`test_loadgen_reliability.py`, `test_loadgen_reconnect_experiment.py`), and analysis/capacity/monitoring scripts (`test_metrics.py`, `test_experiments_analysis.py`).

---

## 5. Experimental Setup and Methodology

### 5.1 Environment and Constraints
- **Host Hardware:** Laptop with Intel i5-1235U CPU and 8 GB physical RAM (available free RAM measured between `1.08 GB` and `1.39 GB` during evaluation).
- **Operating System & Runtime:** Windows 11, Python `3.13.15` (`.venv`), `pytest 9.2.0`, `pytest-asyncio 1.5.0`.
- **Network Emulation (`labnet/`):** Linux network namespaces (`cn-client` `10.20.0.1/24` and `cn-server` `10.20.0.2/24`) with `tc qdisc netem` for controlled symmetric delay and packet loss.
- **Safety Gate:** Because live desktop available RAM remained below the `2.0 GB` safety threshold (`1.081 GB` measured by `experiments/monitor_resources.py`), 2,000-client live runs and 5-repetition matrix sweeps were **not** executed on this machine to avoid OS memory exhaustion. Existing 1-, 5-, and 20-client baseline logs (`results/*.txt`, `tcp_nodelay_*.txt`) and single-run `labnet` RTT measurements are analyzed honestly alongside the analytical capacity model.

### 5.2 Emulation vs. Real Exam Day Differences
Loopback tests on Windows omit physical NIC queuing, campus router buffers, real NAT state-table expiration, and distributed clock jitter across 2,000 student laptops. Even in `labnet/`, symmetric `netem` delay approximates RTT and loss on a single host CPU rather than independent distributed student machines.

---

## 6. Results, Analysis, and Transport-Layer Evidence

### 6.1 Recorded Load-Generator and Server Metrics

| Run Log | Server | Clients (Succ/Total) | Duration (s) | Throughput (clients/s) | Avg Client Latency (s) | Notes |
|---|---|---:|---:|---:|---:|---|
| `async_baseline_5.txt` | Async `:5001` | 5 / 5 | 10.3866 | 0.4814 | 10.3522 | `TCP_NODELAY=0`, 5 heartbeats |
| `threaded_baseline_5.txt` | Threaded `:5000` | 5 / 5 | 10.2166 | 0.4894 | 10.1791 | `TCP_NODELAY=0`, 5 heartbeats |
| `async_clean_20.txt` | Async `:5001` | 20 / 20 | 13.8443 | 1.4446 | 10.2206 | 0% slow/disconnect, 20 heartbeats |
| `threaded_clean_20.txt` | Threaded `:5000` | 20 / 20 | 13.9175 | 1.4370 | 10.2555 | 0% slow/disconnect, 20 heartbeats |
| `threaded_baseline_20.txt` | Threaded `:5000` | 16 / 20 | 20.4735 | 0.7815 | 12.4919 | 4 seeded disconnects, 4 slow clients |
| `tcp_nodelay_0_output.txt` | Threaded `:5000` | 1 / 1 | 10.2085 | 0.0980 | 10.2062 | Single client, Nagle enabled |
| `tcp_nodelay_1_output.txt` | Threaded `:5000` | 1 / 1 | 10.1239 | 0.0988 | 10.1226 | Single client, Nagle disabled (`~84 ms` faster) |

Aggregate shutdown summaries (`results/async_server_metrics.txt` and `results/threaded_server_metrics.txt`):
- **Async Server:** `25` connections (`0` rejected), `150 / 150` requests succeeded (`0` errors), max queue length `0`, average request latency **`0.033937 s`**, max **`0.281856 s`**.
- **Threaded Server:** `55` connections (`0` rejected), `318 / 318` requests succeeded (`0` errors), max queue length `0`, average request latency **`0.058581 s`**, max **`0.893990 s`**.
- **Idle Resource Baseline (`resource_usage.csv`):** `5%` CPU, `1.3 GB` available RAM (idle only; under-load captures remain pending).
- **Network Emulation (`labnet/README.md`):** `0.098 ms` baseline RTT vs. `100.471 ms` under `50 ms` per-direction `netem` delay (`0%` loss).

*Statistical Note:* Only single-run baselines exist in `results/`; the 5-repetition Student's t 95% confidence-interval pipeline is implemented and verified in `experiments/analyze_results.py`, awaiting a >=2 GB RAM execution host.

### 6.2 Transport-Layer Evaluation (Assignment Section 3.4 Items 1–8)

1. **Listen backlog and accept queue:** Both servers configure `backlog=128` (`request_queue_size=128` in `ExamTCPServer`; `backlog=128` in `asyncio.start_server`). At a 60 s burst arrival rate (`33.33 conn/s`), an average accept latency of 50 ms holds only `~1.67` sockets in the accept queue; even a 10 s burst (`200 conn/s`) holds `~10` sockets at 50 ms, well inside `128`, though kernel `net.core.somaxconn` caps the effective backlog on Linux and remains pending `nstat` verification inside `labnet/`.
2. **SYN queue and client behavior:** With `tcp_max_syn_backlog` holding half-open `SYN_RECV` connections for ~1 RTT (`~20 ms` campus), steady bursts occupy `< 5` slots. When SYNs are dropped (e.g., 2% mobile loss), RFC 6298 exponential backoff yields `1 s, 3 s, 7 s, 15 s, 31 s` cumulative delays (analytical expectation `+20.8 ms` at `p=0.02`, `+124.9 ms` at `p=0.10`).
3. **TIME_WAIT:** Persistent connections (1 socket per student) generate `~0.56 conn/s` over an hour (`~33` `TIME_WAIT` sockets at 60 s MSL), whereas a per-request model at `133.33 req/s` would accumulate `8,000` `TIME_WAIT` sockets on Linux (or `16,000` on Windows 120 s default), risking ephemeral-port exhaustion (`16,384` Windows ports $\Rightarrow 136.5\text{ conn/s}$ ceiling). Notably, Linux `tcp_fin_timeout` controls `FIN_WAIT_2`, **not** `TIME_WAIT` (`2*MSL = 60 s` constant unless `SO_LINGER`/reuse is used)—kernel verification inside `labnet/` is pending.
4. **Keep-alive vs. application heartbeat:** Both servers enable `SO_KEEPALIVE=1`, but default OS timers take `~7,875 s` (Linux) or `~7,210 s` (Windows) to detect dead peers. Application `HEARTBEAT` frames combined with `IDLE_TIMEOUT = 120 s` and `READ_TIMEOUT = 30 s` detect dead or hung clients within 2 minutes while keeping NAT mappings warm.
5. **Nagle's algorithm and delayed ACK:** Both servers set `TCP_NODELAY=1`. In `loadgen`, single-client runs showed total elapsed time dropping from `10.2085 s` (`TCP_NODELAY=0`) to `10.1239 s` (`TCP_NODELAY=1`). Full packet traces (`tcpdump`) showing delayed-ACK stalls remain pending Linux capture.
6. **Socket buffers and flow control:** Exam papers here are small JSON objects (1 question in `exam_server.db`), so default OS `SO_SNDBUF`/`SO_RCVBUF` never stall `PAPER` transfers; larger multi-page papers to 2 Mbps mobile clients would be bounded by `rwnd` and `drain()` backpressure in `server_async.py`.
7. **Congestion control and loss:** Verified in `labnet/` with `50 ms` one-way delay producing `100.471 ms` RTT. `ss -ti` `cwnd`/retransmission profiling under 2% mobile loss is documented in `labnet/capture_guide.md` and pending Linux execution.
8. **Connection reuse:** Reusing one TCP socket per student for `LOGIN`, `GET_PAPER`, `SAVE`, `HEARTBEAT`, and `SUBMIT` eliminates repeated 3-way handshakes and keeps `TIME_WAIT` negligible, while `RESUME` preserves answer state if a link drops.

---

## 7. Analytical Capacity Model and Comparison (`capacity_model.py`)

Using Assignment Section 4.4 formulas and observed server latencies (`0.033937 s` async, `0.058581 s` threaded):

| Model Component | Analytical Formula / Assumption | Computed Value | Comparison & Breakdown Insight |
|---|---|---|---|
| **Arrival & Queue Sizing** | $N=2000$ in $60\text{ s}$ ($\lambda=33.33\text{ /s}$) or $10\text{ s}$ ($\lambda=200\text{ /s}$); $W_{\text{accept}}\approx 0.05\text{ s}$ | $L_{\text{accept}} = 1.67$ (60 s), $10.0$ (10 s); $L_{\text{SYN}} = 4.0$ (10 s @ 20 ms RTT) | `backlog=128` suffices unless accept loop stalls under PBKDF2/GIL contention. |
| **Little's Law ($L=\lambda W$)** | Steady state: $2000$ saves/30s + $2000$ HB/30s $=133.33\text{ req/s}$; Spike: $2000$ submits/5s $=400\text{ req/s}$ | Steady $L=4.53$ (async), $7.81$ (threaded); Spike $L=13.58$ (async), $23.43$ (threaded) | Observed 20-client clean run had $\lambda_{\text{save}}=4.33\text{ /s}$ (100% success, max queue `0`). |
| **Server Capacity (M/M/1 & M/M/c)** | $\mu_{\text{async}} = 1/0.033937 = 29.47\text{ req/s}$; $\mu_{\text{threaded}} = 1/0.058581 = 17.07\text{ req/s}$ | M/M/1 unstable at $133.3\text{ req/s}$ ($\rho=4.52$); M/M/8 stable ($\rho=0.566, W=35.0\text{ ms}$) | **Breakdown:** M/M/c models CPU-parallel `LOGIN` (PBKDF2), but breaks down for `SAVE`/`SUBMIT` because SQLite WAL serializes writes to 1 writer at a time (`synchronous=FULL` fsync ceiling). |
| **TIME_WAIT Estimate** | $L_{\text{TW}} = \lambda_{\text{conn}} \times T_{\text{TW}}$ | Persistent: `33.3` sockets (`60 s`); Per-request: `8,000` (Linux), `16,000` (Windows) | Per-request connections approach Windows' `136.5 conn/s` ephemeral-port limit (`16,384 / 120 s`). |
| **SYN Loss Delay** | Geometric backoff $(1, 2, 4, 8, 16\text{ s})$ | $p=0.02 \Rightarrow +0.0208\text{ s}$; $p=0.05 \Rightarrow +0.0556\text{ s}$; $p=0.10 \Rightarrow +0.1249\text{ s}$ | Mean delay stays small, but tail latency jumps to $1\text{–}7\text{ s}$ for affected clients. |
| **Dead-Peer Detection** | `SO_KEEPALIVE` defaults vs. server timeouts | Linux `7,875 s` / Windows `7,210 s` vs. `IDLE_TIMEOUT = 120 s` / `READ_TIMEOUT = 30 s` | Application timeouts reclaim dead connections $>60\times$ faster than OS keep-alive defaults. |

---

## 8. Security Hardening and Side Effects

- **Password & Token Security:** Passwords use per-user 16-byte random salts and `200,000`-iteration PBKDF2-HMAC-SHA256 (`hmac.compare_digest`). Session tokens are 32-byte `secrets.token_urlsafe` values stored only as SHA-256 digests (`session.py`).
- **Framing & Input Validation:** Rejects non-dict JSON, zero/oversized frames (`> 1 MiB`), negative/non-integer `client_seq`, empty `request_id`, and unauthenticated commands; all SQL queries use parameterized `?` placeholders.
- **Overload & NAT-Aware Rate Limiting:** `ConnectionLimiter(2000)`, `RequestLimiter(500)` / `AsyncRequestLimiter(500 + 200 wait)`, and `RateLimiter(10 req/s)` keyed by `student_id` post-login. **Side Effect on NAT-ed Labs:** Before `LOGIN` completes, students sharing one NAT IP share the single `10 req/s` IP bucket—during a simultaneous 50-student lab login burst, legitimate unauthenticated logins from the same NAT gateway can temporarily receive `"Rate limit exceeded"` and must retry with backoff.
- **Honest Security Limitations:** No TLS encryption (credentials and tokens travel in plaintext over TCP inside the isolated lab); `server_threaded.py` binds to `0.0.0.0:5000`; no account-lockout counter on repeated failed passwords; SYN-flood and slowloris lab testing with `tc`/`iptables` was not executed on Windows.

---

## 9. Trade-Off Discussion and Stakeholder Recommendations

1. **Recommended Concurrency Model:** **V3 (`server_async.py`)** is recommended over V1 (`server_threaded.py`). Async avoids allocating per-connection OS thread stacks for up to 2,000 idle-mostly exam connections, demonstrated lower mean request latency (`33.9 ms` vs. `58.6 ms`), and absorbs micro-bursts smoothly via its 200-slot `AsyncRequestLimiter` queue rather than dropping requests immediately.
2. **Connection Closure Policy:** Clients hold a **persistent TCP connection** and initiate close only after `SUBMIT_ACK` (so `TIME_WAIT` accumulates on distributed student hosts rather than the exam server), while the server closes only on idle/read timeout (`120 s` / `30 s`) or connection rejection.
3. **Timeout Values (`IDLE=120 s`, `READ=30 s`):** Generous enough that a mobile student paused for 60–90 s or experiencing transient packet loss is not dropped, while capping half-finished slow-header attacks (`READ_TIMEOUT = 30 s`).
4. **Rate & Connection Limits (`MAX_CONNECTIONS=2000`, `RateLimiter=10/s`):** Protects single-host memory while avoiding campus NAT lockout post-login; for large NAT labs (>10 logins/s from one IP), a pre-login IP burst allowance (e.g., 50 req/s per IP) is recommended as future tuning.
5. **Flush Policy (`synchronous=FULL` per-save):** Prioritizes exam integrity ("zero lost acknowledged answers") over raw write throughput. Under a 2,000-client 5-second deadline spike, synchronous SQLite `fsync` serialization is the primary bottleneck; future scaling would require group commit or PostgreSQL.
6. **Overload Behavior:** Threaded rejects excess in-flight requests immediately (`"Server busy. Retry shortly."`); Async queues up to 200 requests for up to 5 s before rejecting. Both preserve existing connections so clients can retry idempotently without losing state.
7. **Reconnection Storms:** `loadgen.py`'s `reconnect_and_resume()` uses truncated exponential backoff with random jitter (`initial=0.1 s`, `max=1.0 s`, up to 3 attempts) so reconnecting students do not synchronize into a thundering herd, and `RESUME` restores all saved answers cleanly.

---

## 10. Ethical Considerations, Limitations, and Lessons Learned

- **Ethics:** All load tests and `labnet/` emulation scripts operate strictly in loopback or isolated namespaces; no external or university infrastructure was targeted.
- **Technical Limitations:** (1) `2,000`-client capacity is configured, not empirically proven due to `< 2 GB` free RAM on the 8 GB host; (2) 5-repetition CI sweeps, `--submit-spike` live measurements, under-load CPU/RAM logging, and Linux `ss`/`nstat`/`.pcap` traces remain pending Linux/higher-RAM execution; (3) `EXAM_DEADLINE` is process-relative (resets to +1 hour on restart) rather than persisted in SQLite; (4) `server_threaded.py` and `server_async.py` should not share `exam_server.db` concurrently in production.
- **Lessons Learned:** Separating idle vs. mid-frame read timeouts defeats slow-header stalls without hurting legitimate idle students; idempotent `request_id` tracking paired with WAL `synchronous=FULL` makes reconnect/restart recovery deterministic; and hardware RAM constraints make analytical modeling essential alongside empirical micro-benchmarks.

---

## 11. References and Declaration of Tools and AI Assistance

### References
1. Eddy, W. (2022). *RFC 9293: Transmission Control Protocol (TCP)*. IETF.
2. Braden, R. (1989). *RFC 1122: Requirements for Internet Hosts — Communication Layers*. IETF.
3. Paxson, V., Allman, M., Chu, J., & Sargent, M. (2011). *RFC 6298: Computing TCP's Retransmission Timer*. IETF.
4. Allman, M., Paxson, V., & Blanton, E. (2009). *RFC 5681: TCP Congestion Control*. IETF.
5. Eddy, W. (2007). *RFC 4987: TCP SYN Flooding Attacks and Common Mitigations*. IETF.
6. Kurose, J., & Ross, K. *Computer Networking: A Top-Down Approach* (9th ed.). Pearson.
7. SQLite Documentation. *Write-Ahead Logging (WAL)* and *PRAGMA synchronous*. https://www.sqlite.org/wal.html

### Declaration of Tools and AI Assistance
- **Development & Testing Tools:** Python 3.13 (`socketserver`, `asyncio`, `sqlite3`, `hashlib`, `secrets`, `unittest.mock`), `pytest` / `pytest-asyncio`, Linux `ip netns` & `tc netem`, PowerShell audit scripts.
- **AI Assistance:** AI coding/documentation assistance was used to audit project requirements, expand automated regression tests (`test_server_parity_and_auth.py`, `test_experiments_analysis.py`), create offline analysis/monitoring scripts (`monitor_resources.py`, `analyze_results.py`, `capacity_model.py`), and structure technical documentation. All code, tests, and measured numbers were verified directly by executing the scripts and test suite against the workspace.
