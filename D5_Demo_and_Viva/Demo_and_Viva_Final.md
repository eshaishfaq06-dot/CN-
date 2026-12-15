# D5 – Final 10-Minute Demonstration Plan and Viva Guide

**Group Members:** Hina Ishtiaq (`SP25-BSE-149`) and Esha Ishfaq (`SP25-BSE-038`)

---

## 1. Minute-by-Minute 10-Minute Presentation & Live Demo Plan

| Time | Segment | Lead | Exact Action / Talking Points |
|---|---|---|---|
| **0:00 – 1:15** | Problem & Stakeholders | Esha Ishfaq | Explain the 2,000-student exam scenario, campus NAT labs, mobile packet loss, and stakeholder conflicts (durability vs latency, NAT vs per-IP limits). |
| **1:15 – 2:30** | Protocol & Storage Design | Esha Ishfaq | Walk through Figure 1 & Figure 2: 4-byte `!I` length-prefixed JSON framing, `LOGIN`/`RESUME`/`SAVE`/`HEARTBEAT`/`SUBMIT`, SHA-256 tokens, and SQLite WAL (`synchronous=FULL`). |
| **2:30 – 3:30** | Threaded vs. Async Servers | Hina Ishtiaq | Compare `server_threaded.py` (`ThreadingMixIn`, `:5000`) and `server_async.py` (`asyncio` + `to_thread()` + 200-slot waiting queue, `:5001`). |
| **3:30 – 7:00** | **Live Demo (Core + Failure/Recovery)** | Hina Ishtiaq | Start `server_async.py`, run `test_async_client.py` (`LOGIN` + `GET_PAPER`), run `test_server_parity_and_auth.py` and `test_crash_restart_durability.py` live to prove `SAVE`, `ACK`, `RESUME`, `SUBMIT`, and crash persistence, then inspect `exam_server.db` read-only. |
| **7:00 – 8:30** | Experiments & Capacity Math | Esha Ishfaq | Present saved results (`33.9 ms` async vs `58.6 ms` threaded), `E3_01`–`E3_04` screenshots, `labnet` `100.47 ms` RTT, `capacity_model.py` outputs, and explain why `< 2 GB` RAM blocked large live runs. |
| **8:30 – 10:00** | Full Test Suite & Wrap-Up | Both | Run `python -m pytest -q .\tests` (`63 passed`), stop the server with `Ctrl+C` to show `ServerMetrics.display()`, and answer viva questions. |

---

## 2. Exact Live Demo Commands & Expected Outputs

> Run from `D:\Hina\Semester 4\Computer Networks\Online Exam Server` after activating `.venv`: `.\.venv\Scripts\Activate.ps1`

1. **Pre-demo RAM & Port Check:**
   ```powershell
   python .\experiments\monitor_resources.py --run-id demo-check --phase "Idle baseline" --samples 1 --no-write
   Get-NetTCPConnection -LocalPort 5000,5001 -ErrorAction SilentlyContinue
   ```
   *Expected:* Reports current CPU % and available RAM; confirms ports `5000` and `5001` are free before starting a server.

2. **Start Async Server (Terminal 1):**
   ```powershell
   python .\server_async.py
   ```
   *Expected:* Logs `Async Online Exam Server started`, `Listening on 127.0.0.1:5001`, `Concurrency model: asyncio`.

3. **Run Manual Client against Live Server (Terminal 2):**
   ```powershell
   python .\test_async_client.py
   ```
   *Expected:* Prints `Login response: LOGIN_ACK`, `GET_PAPER response:` with question 1 (`What is TCP?`), and `PASS: Async TCP GET_PAPER test`.

4. **Demonstrate Full Lifecycle Parity (`LOGIN`, `GET_PAPER`, `SAVE`+`ACK`, `HEARTBEAT`, `RESUME`, `SUBMIT`, Post-Submit Lock) + Crash/Restart Durability (on isolated temp DBs):**
   ```powershell
   python -m pytest -v .\tests\test_server_parity_and_auth.py .\tests\test_crash_restart_durability.py -p no:cacheprovider
   ```
   *Expected:* `5 passed` (threaded parity, async parity, NAT rate isolation, threaded busy rejection, and subprocess crash/restart durability).

5. **Inspect SQLite WAL & Existing Database Records (Read-Only):**
   ```powershell
   python -c "import sqlite3; c=sqlite3.connect('file:exam_server.db?mode=ro', uri=True); print('WAL:', c.execute('PRAGMA journal_mode').fetchone()[0]); print('Answers:', c.execute('SELECT COUNT(*) FROM answers').fetchone()[0]); print('Submissions:', c.execute('SELECT COUNT(*) FROM submissions').fetchone()[0]); c.close()"
   ```
   *Expected:* `WAL: wal`, `Answers: 67`, `Submissions: 6`.

6. **Show Offline Analysis, Analytical Capacity Model & Full Test Suite:**
   ```powershell
   python .\experiments\analyze_results.py
   python .\experiments\capacity_model.py
   python -m pytest -q .\tests -p no:cacheprovider
   ```
   *Expected:* Prints all 7 loadgen summaries + 2 server metrics summaries, full Section 4.4 JSON calculations, and `63 passed`.

7. **Graceful Server Shutdown (Terminal 1):** Press `Ctrl+C` -> prints `========== SERVER METRICS ==========` showing connection and request counts and latency summary.

### Troubleshooting Notes During Demo
- **`Address already in use` on port 5000 or 5001:** Check `Get-NetTCPConnection -LocalPort 5000,5001` for an old server window and close it with `Ctrl+C`.
- **Running `pytest` without `.\tests`:** Always pass `.\tests` (or use `pytest.ini`, which sets `testpaths = tests`), because root `test_async_login.py` opens a socket at import time.
- **Do not run `create_load_students.py` without backing up `exam_server.db`**, and do not run heavy `loadgen.py` sweeps if `monitor_resources.py` warns `< 2.0 GB` free RAM.

---

## 3. Individual Viva Questions & Simple Answers (Hina Ishtiaq & Esha Ishfaq)

1. **Why do we need a 4-byte length prefix over TCP?** TCP is a raw byte stream without message boundaries; one `recv()` can split a JSON message in half or glue two messages together. Reading 4 `!I` bytes first lets `receive_exactly()` read the exact message size.
2. **How do `server_threaded.py` and `server_async.py` differ?** Threaded creates one OS thread per connection (`ThreadingMixIn`) and fails fast when 500 request slots are full. Async handles all sockets on one `asyncio` event loop, runs blocking SQLite/PBKDF2 work in `asyncio.to_thread()`, and adds a 200-slot waiting queue (`5 s` timeout).
3. **Why did `server_async.py` use `asyncio.to_thread()`?** Because `sqlite3` and 200,000-iteration `pbkdf2_hmac` are synchronous; calling them directly in an `async` coroutine would freeze the event loop for every other client.
4. **How does SQLite WAL + `synchronous=FULL` protect answers?** WAL supports concurrent reads while writing, and `synchronous=FULL` forces changes to disk before `save_answer()` returns `ACK`. If the server crashes right after sending `ACK`, the answer survives restart (`test_crash_restart_durability.py`).
5. **How does idempotency work if an ACK is lost?** Clients send a stable `request_id` on retries. Inside the same DB transaction, the server checks `processed_requests(student_id, request_id)` and returns the saved JSON `ACK` without duplicating writes, while `client_seq <= stored` rejects older out-of-order saves.
6. **How do you prevent one student behind a campus NAT from blocking the whole lab?** Before login, `RateLimiter` keys by IP address; as soon as `LOGIN` or `RESUME` succeeds, it switches the key to `student_id` (verified by `test_nat_aware_rate_limit_isolation`).
7. **Why use persistent connections instead of one connection per SAVE?** Opening a new socket per request repeats TCP 3-way handshakes and creates thousands of `TIME_WAIT` sockets (`rate * 60–120 s`), exhausting client ephemeral ports (`16,384` on Windows).
8. **Does `tcp_fin_timeout` shorten `TIME_WAIT`?** No, it adjusts `FIN_WAIT_2`. `TIME_WAIT` remains `2 * MSL` (`60 s` on Linux). Having the client close after `SUBMIT_ACK` keeps `TIME_WAIT` off the server.
9. **What does `TCP_NODELAY=1` change?** It turns off Nagle's algorithm so small `SAVE`/`ACK` JSON frames transmit right away instead of waiting for delayed ACKs.
10. **What are the project's honest limitations?** `2,000`-client capacity is configured in `limits.py`, not live-tested due to `< 2 GB` free RAM (`1.081 GB` measured); 5-repetition CI sweeps and Linux `ss`/`nstat`/`.pcap` captures are pending; `EXAM_DEADLINE` resets on server restart; and TCP payloads are unencrypted (lab-only).
