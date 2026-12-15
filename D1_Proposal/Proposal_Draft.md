# D1 – Project Proposal: Transport-Layer Design, Load Testing, and Hardening of a Scalable Online-Exam Server

> **Pending Member Confirmation:** Please insert Group Member 1 and Group Member 2 full names, roll numbers (e.g., `SP25-BSE-149`), submission date, and confirm the final task split before PDF export.

---

## 1. Project Overview and Problem Statement

Universities running timed online examinations for up to 2,000 simultaneous students face severe transport-layer and application-reliability pressures. Students connect from heterogeneous environments: campus computer laboratories (where dozens or hundreds of hosts share a single public IPv4 address behind NAT), residential broadband, and unstable mobile data networks.

Across a single examination, traffic exhibits five distinct stress regimes:
1. **Start-of-exam burst:** Hundreds to thousands of students connect and authenticate within 10–60 seconds.
2. **Steady state:** Persistent client sessions periodically transmit auto-save updates (`SAVE`, roughly every 30 s) and liveness probes (`HEARTBEAT`).
3. **Mid-exam disconnections:** Flaky links cause dropped TCP connections; students reconnect repeatedly and must resume without losing any previously acknowledged answer.
4. **Deadline spike:** Near the exam end time, nearly all active students transmit final submissions (`SUBMIT`) within a 5-second window.
5. **Hostile or accidental overload:** Half-open connection floods, slow clients holding sockets open, and aggressive client retry loops can starve legitimate examinees unless bounded resource controls are enforced.

## 2. Stakeholder-Requirement Matrix

| Stakeholder | Key Concern | Engineering Conflict | Proposed Mitigation |
|---|---|---|---|
| **Students** | Fast login, zero lost acknowledged answers, tolerance of flaky mobile links | Strict timeouts and per-IP rate limits disconnect legitimate students | Token-based `RESUME`, idempotent `SAVE`/`SUBMIT`, `IDLE_TIMEOUT = 120 s`, `READ_TIMEOUT = 30 s` |
| **Invigilators / Exam Cell** | Authoritative server timer, exam integrity, reliable final submission | Durable synchronous disk commits (`synchronous=FULL`) increase request latency | SQLite WAL mode with `synchronous=FULL`, server-clock `remaining_time` in every ACK, post-submit `SAVE` lock |
| **IT Security** | Resist slow-client exhaustion, credential guessing, and floods | Tight rate limits and connection caps can lock out shared-NAT campus labs | PBKDF2-HMAC-SHA256 passwords, SHA-256 session tokens, post-login per-`student_id` rate limiting, isolated lab only for security tests |
| **Network Administrators** | Avoid uplink saturation and kernel buffer/queue bloat | Larger socket buffers and connection counts increase memory and queuing load | Persistent TCP connections per student (avoiding per-request handshakes/`TIME_WAIT`), configurable `TCP_NODELAY` |
| **University Management** | Low cost; runs on modest commodity hardware | Over-provisioning hardware avoids tuning effort but increases cost | Compare `threading` (`V1`) vs `asyncio` (`V3`) on a single host to maximize concurrency per GB RAM |
| **Helpdesk** | Predictable failure modes and diagnosable errors | Complex tuning parameters are harder to explain and troubleshoot | Structured `ERROR` messages, shutdown `ServerMetrics` summary, documented defaults in `limits.py` |

## 3. Objectives and Scope

### 3.1 Functional Objectives (F1–F10)
- **F1 Protocol:** Length-prefixed JSON protocol over TCP supporting `LOGIN`, `RESUME`, `GET_PAPER`, `SAVE`, `HEARTBEAT`, and `SUBMIT`, with authoritative `remaining_time` in every reply.
- **F2 Framing:** 4-byte unsigned big-endian length header + UTF-8 JSON body (1 byte to 1 MiB) handling partial `recv()` reads.
- **F3 Sessions & Resume:** Cryptographically random URL-safe session tokens (`secrets.token_urlsafe(32)`), SHA-256 hashed at rest, restoring saved answers and submission state via `RESUME`.
- **F4 Idempotency:** Deduplication keyed by `(student_id, request_id)` in `processed_requests` plus monotonic `client_seq` rejection for stale updates.
- **F5 Durability:** SQLite in WAL mode with `PRAGMA synchronous = FULL`; acknowledgments returned strictly after `connection.commit()`.
- **F6 Concurrency Models:** Implement and compare **V1** (`server_threaded.py`, `ThreadingMixIn` thread-per-connection) and **V3** (`server_async.py`, `asyncio` event loop offloading blocking SQLite/PBKDF2 work via `asyncio.to_thread`).
- **F7 Timeouts & Dead-Peer Detection:** `IDLE_TIMEOUT = 120 s`, `READ_TIMEOUT = 30 s`, kernel `SO_KEEPALIVE = 1`, and application `HEARTBEAT`.
- **F8 Overload Protection:** `MAX_CONNECTIONS = 2000`, `MAX_IN_FLIGHT_REQUESTS = 500`, `AsyncRequestLimiter` waiting queue (`200` slots, `5 s` timeout), and NAT-aware `RateLimiter` (`10 req/s`).
- **F9 Observability:** Thread-safe `ServerMetrics` tracking connections, requests, errors, queue depth, average/max latency, and bucketed p95/p99 latency.
- **F10 Load Generator:** Configurable multi-client simulator (`loadgen/loadgen.py`) with burst arrival, auto-save, heartbeat, seeded slow/disconnect behaviors, `deadline-spike`, `submit-spike`, `reconnect-and-resume`, source IPv4 binding, `TCP_NODELAY` toggle, and JSON export.

### 3.2 Hardware-Adjusted Non-Functional Targets
The assignment specifies baseline targets for 2,000 clients. Because evaluation is performed on a single commodity laptop (Intel i5-1235U, 8 GB RAM, Windows 11, ~1.1–1.4 GB available RAM during desktop operation), configured server limits (`MAX_CONNECTIONS = 2000`, `MAX_IN_FLIGHT_REQUESTS = 500`) are retained in code while live load execution is scaled safely within available memory (5- and 20-client runs on Windows; isolated Linux namespace emulation in `labnet/`), complemented by analytical capacity extrapolation to 2,000 clients.

## 4. Proposed System Architecture and Technologies

- **Language & Runtime:** Python 3.13 (`socketserver`, `asyncio`, `sqlite3`, `hashlib`, `hmac`, `secrets`, `pytest`, `pytest-asyncio`).
- **Core Modules:** `protocol.py`, `store.py`, `session.py`, `limits.py`, `metrics.py`, `server_threaded.py`, `server_async.py`.
- **Load & Analysis Tools:** `loadgen/loadgen.py`, `experiments/monitor_resources.py`, `experiments/analyze_results.py`, `experiments/capacity_model.py`, `labnet/*.sh`.

```
[Simulated Clients / loadgen.py]
       |  4-byte length-prefixed JSON over TCP (keep-alive, TCP_NODELAY)
       v
[server_threaded.py :5000]  OR  [server_async.py :5001]
       |  limits.py (Connection, Request/Queue, NAT-aware RateLimiter)
       |  metrics.py (Counters, Latency Histograms)
       v
[session.py] ---> [store.py -> exam_server.db (SQLite WAL, synchronous=FULL)]
```

## 5. Experimental Plan (E1–E8) and Methodology

| ID | Experiment | Planned Factors | Primary Observations |
|---|---|---|---|
| E1 | Concurrency comparison | `server_threaded.py` vs `server_async.py` | Latency, throughput, errors, CPU/RAM |
| E2 | Start-of-exam burst | Staggered vs synchronized burst arrivals | Setup delay, backlog (`128`), auth cost |
| E3 | Deadline spike | `--submit-spike`, `TCP_NODELAY` 0 vs 1, WAL durability | Submit latency, `SUBMIT_ACK` success |
| E4 | `TIME_WAIT` & port reuse | Persistent vs short-lived connections | Socket states, ephemeral port consumption |
| E5 | Failures & recovery | Random disconnects, `RESUME`, server restart | Zero lost acknowledged answers |
| E6 | Heterogeneous clients | `labnet/` `tc netem` delay/loss profiles | Per-group RTT, fairness (Jain's index) |
| E7 | Security hardening | Slow clients, rate limits, NAT sharing (lab only) | Legitimate client impact vs protection |
| E8 | TCP tuning | `TCP_NODELAY=0` vs `1`, socket buffers | Small-message SAVE ACK latency |

Methodology requires 5 independent repetitions per configuration with distinct seeds (`mean` and Student's t 95% CI), `monitor_resources.py` CPU/RAM logging, and isolated `labnet/` captures (`ss`, `nstat`, `tcpdump`) where Linux namespaces are available.

## 6. Risk List and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Low available RAM (< 2 GB) on 8 GB laptop | OOM / OS instability under large client counts | Enforce 2 GB pre-run safety gate; cap Windows load runs and extrapolate analytically |
| Shared NAT IP blocked by rate limiter | Entire campus lab locked out | Key `RateLimiter` by `student_id` after `LOGIN`/`RESUME`, IP only pre-auth |
| SQLite write lock contention | Elevated latency under concurrent `SAVE`/`SUBMIT` | WAL mode, `timeout=10`, short transactions, `asyncio.to_thread` |
| Unencrypted plaintext TCP payloads | Credential exposure on untrusted networks | Documented as coursework prototype; run only on localhost/isolated `labnet` |

## 7. Proposed Work Split (Pending Confirmation)

- **Member 1 (`SP25-BSE-149`, Name: `[CONFIRM]`):** Core server implementations (`server_threaded.py`, `server_async.py`), protocol/session/store/limits/metrics modules, load generator, automated tests, analysis scripts, and packaging.
- **Member 2 (Roll No: `[CONFIRM]`, Name: `[CONFIRM]`):** Proposal drafting, literature/RFC review, experimental analysis write-up, final report assembly, and viva preparation.
