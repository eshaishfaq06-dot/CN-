# D5 – 10-Minute Live Demonstration Plan and Individual Viva Guide

## 1. Timed 10-Minute Presentation & Live Demo Plan

| Time | Segment | Lead | Key Points & Actions |
|---|---|---|---|
| **0:00 – 1:15** | Introduction & Objectives | Member 2 | Problem (2,000 students, NAT labs, mobile loss, start burst, deadline spike) & stakeholder trade-offs. |
| **1:15 – 2:30** | System & Protocol Design | Member 1 / 2 | 4-byte length-prefixed JSON framing, `protocol.py`, `session.py`, `store.py` (WAL + `synchronous=FULL`), `limits.py` (NAT-aware rate limit). |
| **2:30 – 3:30** | Threaded vs. Async Architecture | Member 1 | Compare `server_threaded.py` (`ThreadingMixIn` `:5000`) and `server_async.py` (`asyncio` + `to_thread` + bounded wait queue `:5001`). |
| **3:30 – 7:00** | **Live Demo (Core + Failure/Recovery)** | Member 1 | Start server, run live client walkthrough: `LOGIN`, `GET_PAPER`, `SAVE`+`ACK`, `HEARTBEAT`, `SUBMIT`, DB persistence check, and disconnect/`RESUME` recovery + crash/restart test. |
| **7:00 – 8:30** | Experiments & Capacity Model | Member 2 | Show `results/` (5 & 20-client baselines, `33.9 ms` async vs `58.6 ms` threaded), `TCP_NODELAY` effect, `labnet` `100.47 ms` RTT, Little's Law & `TIME_WAIT` calculations, and honest hardware limits. |
| **8:30 – 10:00** | Test Evidence & Conclusion | Both | Run `pytest -q tests` (`63 passed`), summarize honest limitations, and transition to viva Q&A. |

---

## 2. Live Demonstration Execution Checklist (Verified Commands)

> **Safety Note:** Always back up `exam_server.db` before running live write demos, or use a copy of the database. Start from `D:\Hina\Semester 4\Computer Networks\Online Exam Server` with `.venv` activated (`.\.venv\Scripts\Activate.ps1`).

1. **Check available RAM & ports before starting:**
   ```powershell
   python .\experiments\monitor_resources.py --run-id demo-check --phase "Idle baseline" --samples 1 --no-write
   Get-NetTCPConnection -LocalPort 5000,5001 -ErrorAction SilentlyContinue
   ```
2. **Start the Async Server (Terminal 1):**
   ```powershell
   python .\server_async.py
   ```
   *(Or for Threaded Server: `python .\server_threaded.py` on port `5000`.)*
3. **Demonstrate `LOGIN`, `GET_PAPER`, `SAVE`+`ACK`, `HEARTBEAT`, `RESUME`, and `SUBMIT` (Terminal 2):**
   Run the verified automated end-to-end parity & crash-recovery tests live (uses isolated temporary DBs so `exam_server.db` stays untouched):
   ```powershell
   python -m pytest -v .\tests\test_server_parity_and_auth.py .\tests\test_crash_restart_durability.py -p no:cacheprovider
   ```
   Or demonstrate an interactive manual client against the running async server (`127.0.0.1:5001`) using `ASYNCTEST` / `AsyncTest#2026`:
   ```powershell
   python .\test_async_client.py
   ```
   *(If demonstrating `loadgen.py` against `server_threaded.py` on `:5000` with `LOAD001`–`LOAD005`:)*
   ```powershell
   python .\loadgen\loadgen.py --clients 5 --disconnect-chance 0 --slow-client-chance 0 --reconnect-and-resume --seed 42
   ```
4. **Verify SQLite WAL & Persistence (Read-Only Query):**
   ```powershell
   python -c "import sqlite3; c=sqlite3.connect('file:exam_server.db?mode=ro', uri=True); print('WAL:', c.execute('PRAGMA journal_mode').fetchone()[0]); print('Answers:', c.execute('SELECT COUNT(*) FROM answers').fetchone()[0]); print('Submissions:', c.execute('SELECT COUNT(*) FROM submissions').fetchone()[0]); c.close()"
   ```
5. **Show Existing Screenshots & Experiment Outputs:**
   - `F11_Screenshots/Crash_Restart_Durability_Test_Passed.PNG`
   - `F10_Screenshots/E3_01_Three_Client_Submit_Test.PNG` and `E3_02_Database_Submission_Verification.PNG`
   - `E3_Screenshots/E3_03_Nagle_Enabled.PNG` to `E3_06_MultiClient_Nagle_Enabled.PNG`
   - Run offline analysis & capacity scripts live:
     ```powershell
     python .\experiments\analyze_results.py
     python .\experiments\capacity_model.py
     ```
6. **Run Full Automated Test Suite (`63 passed`):**
   ```powershell
   python -m pytest -q .\tests -p no:cacheprovider
   ```
7. **Stop Server Gracefully (`Ctrl+C`)** to display `ServerMetrics.display()` counters.

---

## 3. Feature-by-Feature Technical Explanation

- **Framing (`protocol.py`):** 4-byte unsigned big-endian integer (`!I`) followed by UTF-8 JSON (1 byte to 1 MiB). Loops until `size` bytes arrive to handle TCP segmentation/partial `recv()`.
- **Threaded vs. Async:** `server_threaded.py` creates one OS thread per TCP client (`ThreadingMixIn`); `server_async.py` multiplexes all sockets on one `asyncio` loop and delegates blocking SQLite/PBKDF2 calls to worker threads via `asyncio.to_thread()`, plus adds a 200-slot waiting queue (`5 s` timeout).
- **Sessions & Resume (`session.py`):** `secrets.token_urlsafe(32)` generated on `LOGIN`; only its SHA-256 hash is stored in SQLite (`120 min` TTL). `RESUME` validates the hash, updates `last_seen`, and returns all saved answers plus `submitted` boolean.
- **Idempotency & Stale Protection:** Every `SAVE`/`SUBMIT` carries a unique `request_id`. The server checks `processed_requests(student_id, request_id)` inside the transaction and replays the exact prior JSON response on retries; `SAVE` also rejects `client_seq <= stored_seq`.
- **Durability (`store.py`):** `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = FULL`, `PRAGMA foreign_keys = ON`. `ACK` is returned only after `database_session()` exits cleanly and calls `connection.commit()`.
- **NAT-Aware Rate Limiting (`limits.py`):** Uses `student_id` after `LOGIN`/`RESUME`, falling back to IP address only before authentication, preventing one student's rapid retries from locking out an entire campus NAT lab.

---

## 4. Individual Viva Questions & Answers (Both Group Members)

### Core Networking & Protocol Questions
1. **Q: Why can't we just call `sock.recv(4096)` once per message over TCP?**
   **A:** TCP is a byte-stream protocol with no built-in message boundaries. A single message may split across multiple TCP segments (partial read) or two small messages may coalesce into one segment. Our 4-byte `!I` length prefix + `receive_exactly()` loop guarantees exact message reconstruction.
2. **Q: What does `TCP_NODELAY=1` do, and why did we enable it?**
   **A:** It disables Nagle's algorithm so small `SAVE`/`ACK` JSON frames are transmitted immediately without waiting for an outstanding ACK or MSS-sized payload, avoiding 40–200 ms Nagle + Delayed-ACK stalls.
3. **Q: Why are persistent connections better than one TCP connection per `SAVE`?**
   **A:** Per-request connections repeat 3-way handshakes (adding RTT latency) and cause rapid `TIME_WAIT` accumulation (`rate * 60–120 s`), risking client-side ephemeral port exhaustion (`16,384` ports on Windows / `28,232` on Linux).
4. **Q: Does `tcp_fin_timeout` shorten `TIME_WAIT` on Linux?**
   **A:** No—that is a common misconception. `tcp_fin_timeout` controls `FIN_WAIT_2`, whereas `TIME_WAIT` is fixed at `2 * MSL` (`60 s` in Linux). Controlling who initiates close (client closes after `SUBMIT_ACK`) keeps `TIME_WAIT` off the server.
5. **Q: Why use application `HEARTBEAT` if `SO_KEEPALIVE` is enabled?**
   **A:** OS `SO_KEEPALIVE` defaults wait ~2 hours (`7,200 s`) before probing, and do not verify that the application loop is healthy. Application `HEARTBEAT` + `IDLE_TIMEOUT = 120 s` detects dead peers in 2 minutes and keeps NAT state tables alive.

### Concurrency, Database & Reliability Questions
6. **Q: Compare `server_threaded.py` and `server_async.py` — which do you recommend and why?**
   **A:** `server_async.py` (`V3`). Thread-per-connection allocates an OS thread stack per idle student, whereas `asyncio` handles idle sockets on one event loop and uses `asyncio.to_thread()` only during active DB/PBKDF2 work, yielding lower observed average latency (`33.9 ms` vs `58.6 ms`) and graceful queueing (`200` wait slots).
7. **Q: Why did you use `asyncio.to_thread()` in `server_async.py`?**
   **A:** Python's `sqlite3` and 200,000-iteration `hashlib.pbkdf2_hmac` are synchronous/blocking. Calling them directly inside an `async def` coroutine would freeze the entire event loop for all 2,000 clients.
8. **Q: What does SQLite WAL mode + `PRAGMA synchronous = FULL` guarantee, and what is the cost?**
   **A:** WAL allows concurrent readers while a writer commits, and `synchronous = FULL` flushes commits to disk before `SAVE` returns `ACK`, guaranteeing zero lost acknowledged answers on server crash. The cost is serialized single-writer `fsync` latency (~30–60 ms observed mean).
9. **Q: How do you prevent duplicate answers or corrupted state when a client retries a `SAVE` after a lost `ACK`?**
   **A:** Two mechanisms: `(student_id, request_id)` in `processed_requests` replays the exact original `ACK` JSON, and `client_seq <= existing.client_seq` rejects stale/older answers.
10. **Q: How is authentication secured without storing plaintext passwords or tokens?**
    **A:** Passwords use unique 16-byte salts with 200,000-iteration PBKDF2-HMAC-SHA256 verified via `hmac.compare_digest()`. Session tokens (`secrets.token_urlsafe(32)`) are SHA-256 hashed before storing in `sessions`.

### Performance, Capacity & Limitations Questions
11. **Q: What does Little's Law ($L = \lambda W$) tell us about the exam server?**
    **A:** At steady state (`133.33 req/s`) and async observed latency (`33.9 ms`), on average `L ≈ 4.53` requests are simultaneously in flight; during a 5-second deadline spike (`400 req/s`), `L ≈ 13.6` requests (assuming service rate holds), though SQLite single-writer serialization pushes `W` higher under real saturation.
12. **Q: What are the honest limitations of the current prototype?**
    **A:** (1) `2,000`-client live load was not run because host free RAM was `< 2 GB` (`1.08–1.39 GB`), (2) 5-repetition CI sweeps and Linux `ss`/`nstat`/`.pcap` captures are pending a higher-RAM Linux/WSL2 run, (3) plaintext TCP lacks TLS, and (4) the 1-hour exam timer resets on server restart (`EXAM_DEADLINE = time.time() + 3600`).
