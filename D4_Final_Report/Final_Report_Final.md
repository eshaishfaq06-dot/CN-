# Transport-Layer Design, Load Testing, and Hardening of a Scalable Online-Exam Server

*Computer Networks — Assignment 3 Final Technical Report (Deliverable D4)*

**Submitted by: Hina Ishtiaq (SP25-BSE-149) and Esha Ishfaq (SP25-BSE-038)   |   Environment: Windows 11 / Python 3.13.15 / SQLite WAL / Linux netns (labnet)**


## 1. Problem Analysis and Stakeholder Requirements

Holding a timed online mid-term exam for 2,000 concurrent students puts sharp, conflicting demands on a single server. Unlike casual web browsing, an exam session generates synchronized traffic spikes at fixed moments and cannot tolerate silent data loss. Students join from three distinct access environments: campus computer laboratories (where dozens of machines share a single public IPv4 address behind NAT), residential broadband, and unstable mobile data links with higher round-trip delay and packet loss.

Across an hour-long exam, the server experiences five operational situations: (1) a start-of-exam burst when most students log in within 10 to 60 seconds, (2) a steady-state phase of periodic auto-saves and application heartbeats, (3) mid-exam connection drops where clients must reconnect and recover previously acknowledged answers, (4) a deadline spike when students submit within the last 5 seconds, and (5) accidental retry storms or deliberate overload from slow clients holding connections open.


| Stakeholder | Primary Requirement | Engineering Conflict | Design Resolution |
| --- | --- | --- | --- |
| Students | Fast login, zero lost answers, tolerance for flaky mobile links | Aggressive timeouts and IP caps drop legitimate mobile or lab users | IDLE_TIMEOUT=120s, READ_TIMEOUT=30s, token RESUME, idempotent retries |
| Invigilators / Exam Cell | Authoritative server timer and reliable final submission | Synchronous disk flushes increase SAVE and SUBMIT latency | SQLite WAL + synchronous=FULL; server clock remaining_time in every reply |
| IT Security | Resist slow-client exhaustion, credential guessing, and floods | Strict per-IP throttling blocks shared campus NAT gateways | PBKDF2-HMAC-SHA256 passwords, SHA-256 tokens, post-login per-student rate limits |
| Network Administrators | Avoid uplink saturation and ephemeral-port exhaustion | Large socket buffers and short-lived sockets raise TIME_WAIT load | One persistent TCP connection per student, TCP_NODELAY=1, bounded slots |
| University Management | Low-cost deployment on modest commodity hardware | Over-provisioning avoids concurrency tuning but raises cost | Compare threaded (V1) vs asyncio (V3) models on one 8 GB machine |
| Helpdesk | Clear failure modes and easy troubleshooting | Complex kernel/application limits can obscure failure reasons | Explicit JSON ERROR messages and ServerMetrics shutdown counters |


## 2. Background on Transport-Layer Mechanisms

Designing an exam server over raw TCP requires reasoning about how kernel socket queues, timers, and congestion control behave under burst and loss conditions rather than treating sockets as idealized pipes.

- **TCP Handshake Queues (RFC 9293):** A listening socket maintains two queues: a half-open SYN_RECV queue sized by net.ipv4.tcp_max_syn_backlog and a completed accept queue bounded by min(listen(backlog), net.core.somaxconn). If the accept loop stalls during a login burst, completed connections queue up and eventually overflow.
- **SYN Retransmission and RTO Backoff (RFC 6298):** When an initial SYN or SYN-ACK packet is lost, the client TCP stack retries using exponential backoff starting from a 1-second initial RTO, producing cumulative connection setup delays around 1 s, 3 s, 7 s, 15 s, and 31 s.
- **TIME_WAIT and Ephemeral Ports (RFC 9293):** Whichever endpoint sends the initial FIN enters TIME_WAIT for 2*MSL (60 s in Linux, ~120 s default on Windows) so delayed segments from the old 4-tuple cannot corrupt a reused port. High-rate short-lived connections quickly exhaust the client ephemeral port pool.
- **Keep-Alive vs. Application Heartbeats (RFC 1122):** Default SO_KEEPALIVE timers wait roughly two hours (7,200 s idle plus probes) before declaring a peer dead. Application-level heartbeats detect dead peers within minutes and keep NAT translations from expiring.
- **Nagle's Algorithm and Delayed ACK (RFC 9293 / RFC 1122):** Nagle's algorithm holds small outgoing writes while previous bytes remain unacknowledged. Paired with receiver delayed ACKs (40–200 ms), small request-response frames can experience unnecessary stalls unless TCP_NODELAY disables Nagle.
- **Congestion Control and SYN Flood Mitigations (RFC 5681, RFC 4987):** Packet loss on cellular links shrinks the congestion window (cwnd) and forces retransmissions during larger question-paper downloads. Under SYN floods, SYN cookies avoid half-open state allocation until the final ACK arrives.

## 3. System and Protocol Design


### 3.1 Software Architecture

We structured the prototype into single-purpose modules using Python 3.10+ standard library primitives so both concurrency models share the exact same framing, storage, session, and limiter logic. Figure 1 shows how incoming client sockets pass through protocol framing into either server_threaded.py or server_async.py, both backed by limits.py, metrics.py, session.py, and store.py.


![Figure 1: Modular software architecture sharing protocol, limits, metrics, session, and SQLite storage layers.](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig1_system_architecture.png)
*Figure 1: Modular software architecture sharing protocol, limits, metrics, session, and SQLite storage layers.*


### 3.2 Message Framing and Application Protocol (protocol.py)

Because TCP delivers a continuous byte stream rather than message records, a single recv() call may return half a header or part of a JSON payload. Every frame therefore starts with a 4-byte unsigned network-byte-order integer (!I) indicating the byte length of the UTF-8 JSON body. Frames of length 0 or exceeding MAX_MESSAGE_SIZE (1 MiB, 1,048,576 bytes) raise ValueError immediately, and receive_exactly() loops until all bytes arrive or raises ConnectionError on premature socket closure.


| Request Type | Principal Request Fields | Reply Type | Reply Fields & Behavior |
| --- | --- | --- | --- |
| LOGIN | student_id, password | LOGIN_ACK / ERROR | Returns student_id, 32-byte URL-safe token, remaining_time |
| RESUME | token | RESUME_ACK / ERROR | Validates SHA-256(token); returns saved answers[], submitted flag, remaining_time |
| GET_PAPER | (authenticated session) | PAPER / ERROR | Returns ordered questions[] from SQLite and remaining_time |
| SAVE | question_id, client_seq >= 1, answer, request_id | ACK / ERROR | Commits answer + processed_requests first; returns sequence_number, question_id, remaining_time |
| HEARTBEAT | optional sequence_number | ACK / ERROR | Echoes sequence_number and authoritative remaining_time |
| SUBMIT | request_id, optional sequence_number | SUBMIT_ACK / ERROR | Idempotently inserts into submissions; blocks any later SAVE |

Every server response carries remaining_time = max(0, int(EXAM_DEADLINE - time.time())) computed from the server clock. Figure 2 traces a complete student session including a mid-exam TCP disconnection and recovery via RESUME.


![Figure 2: End-to-end protocol message sequence including durable SAVE, disconnect recovery via RESUME, and SUBMIT.](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig2_protocol_flow.png)
*Figure 2: End-to-end protocol message sequence including durable SAVE, disconnect recovery via RESUME, and SUBMIT.*


### 3.3 Sessions, Idempotency, and Durability Rationale

On successful login, session.py generates a 32-byte URL-safe token via secrets.token_urlsafe(32) and stores only its SHA-256 digest in the sessions table with a 120-minute expiry (upserted per student_id so a new login replaces older sessions). When a student retries SAVE or SUBMIT after losing an ACK, both servers execute a single atomic SQLite transaction that (1) checks submissions to block saves after final submission, (2) checks processed_requests(student_id, request_id) and replays the stored JSON reply verbatim if found, and (3) compares client_seq against the stored sequence in answers to reject stale updates (client_seq <= stored).

For durability, store.py configures SQLite with PRAGMA journal_mode = WAL, PRAGMA synchronous = FULL, PRAGMA foreign_keys = ON, and a 10-second busy timeout. We chose synchronous per-save commit rather than delayed group commit: save_answer() returns ACK only after database_session() commits without error. That costs disk sync latency per write, but guarantees zero lost acknowledged answers if the server crashes immediately after sending ACK. Table 2 summarizes the six SQLite tables enforcing referential integrity and idempotency.


| Table | Primary Key | Key Columns & Constraints | Reliability Role |
| --- | --- | --- | --- |
| students | student_id | password_salt, password_hash | PBKDF2-HMAC-SHA256 credential store |
| questions | question_id | question_text, option_a..option_d | Authoritative exam paper questions |
| answers | (student_id, question_id) | client_seq, answer, updated_at; FK students & questions | Latest monotonic answer per student and question |
| submissions | student_id | submitted_at; FK students | Marks final submission and blocks subsequent SAVEs |
| sessions | student_id | token_hash (UNIQUE), created_at, last_seen, expires_at | One active hashed session token per student |
| processed_requests | (student_id, request_id) | response_json, created_at; FK students | Replays exact ACK/SUBMIT_ACK on client retries |


## 4. Implementation and Testing Approach


### 4.1 Threaded (V1) vs. Async (V3) Server Implementations

server_threaded.py subclasses socketserver.ThreadingMixIn and socketserver.TCPServer (daemon_threads = True, allow_reuse_address = True, request_queue_size = 128) listening on 0.0.0.0:5000. Its receive_threaded_message() sets IDLE_TIMEOUT (120 s) while waiting for the first header byte, then switches to READ_TIMEOUT (30 s) for the remaining 3 header bytes and JSON payload. Under load, RequestLimiter wraps a non-blocking BoundedSemaphore(500); if all 500 slots are busy, the threaded server immediately replies with 'Server busy. Retry shortly.'.

server_async.py uses asyncio.start_server(..., backlog=128) bound to 127.0.0.1:5001 by default. Network reads and writes run on the event loop using asyncio.wait_for(..., IDLE_TIMEOUT / READ_TIMEOUT), while blocking SQLite transactions and 200,000-iteration PBKDF2 password checks are dispatched to worker threads via asyncio.to_thread() so they never freeze the event loop. Unlike the threaded model, AsyncRequestLimiter pairs 500 execution slots with a 200-slot waiting queue (5 s timeout) to absorb brief micro-bursts before returning busy errors.

Both servers share ConnectionLimiter(MAX_CONNECTIONS=2000), RateLimiter(CLIENT_REQUEST_RATE=10/s with 60 s stale-entry pruning), SO_KEEPALIVE=1, TCP_NODELAY=1, and ServerMetrics (tracking active/rejected connections, request success/error counts, queue depth, average/max latency, and power-of-two bucketed p95/p99 latency).


### 4.2 Automated Regression Suite (63 Tests)

All automated tests live under tests/ and use tests/conftest.py to redirect store.DATABASE to a fresh temporary SQLite database in pytest's tmp_path so the workspace exam_server.db is never altered. Unit tests cover framing edge cases (partial header/body reads, zero/oversized lengths, malformed JSON), session token expiry, limiter cleanup, and latency histogram buckets. Integration tests spin up real localhost server instances on ephemeral ports to verify connection limits, async waiting-queue timeouts, idle/read timeouts, crash/restart persistence, and full lifecycle parity across both servers.

During project finalization we expanded the existing 55-test suite to 63 tests by adding test_server_parity_and_auth.py (verifying identical full-lifecycle behavior on both servers, PBKDF2 authentication, NAT-aware rate isolation, and busy rejection) and test_experiments_analysis.py (verifying Student's t CIs, result parsing, capacity equations, and resource CSV logging). Table 3 summarizes coverage across all 16 test files, and Figures 3 and 4 show genuine test execution evidence.


| Test Module(s) | Count | Verified Behavior |
| --- | --- | --- |
| test_protocol.py | 5 | 4-byte framing, partial TCP reads, invalid length/JSON rejection, EOF handling |
| test_session.py | 2 | Token creation, SHA-256 lookup, answer recovery, expiration rejection |
| test_limits.py, test_metrics.py | 11 | Connection/request/rate limiters, stale cleanup, connection/request/percentile metrics |
| test_durable_ack.py, _threaded.py, test_idempotency.py | 6 | Commit-before-ACK on both servers, duplicate SAVE/SUBMIT replay, stale seq rejection |
| test_crash_restart_durability.py | 1 | Real subprocess server stop & restart preserving acknowledged SAVE and RESUME |
| test_async_connection_limit.py, _request_queue.py | 3 | Async idle read timeout, 2-conn limit rejection, 200-wait-queue overflow/timeout |
| test_threaded_connection_limit.py, _timeout.py | 3 | Threaded connection-slot ceiling/release, IDLE_TIMEOUT and READ_TIMEOUT triggers |
| test_loadgen_reliability.py, _reconnect_experiment.py | 24 | Seeded selection, percentiles, Jain's fairness, JSON export safety, cancel/join, RESUME retries |
| test_server_parity_and_auth.py, test_experiments_analysis.py | 8 | Threaded vs async parity, PBKDF2 auth, NAT rate isolation, Student's t CI & capacity math |


![Figure 3: Subprocess crash/restart durability test verifying acknowledged SAVE persistence across server restarts.](D:\Hina\Semester 4\Computer Networks\Online Exam Server\F11_Screenshots\Crash_Restart_Durability_Test_Passed.PNG)
*Figure 3: Subprocess crash/restart durability test verifying acknowledged SAVE persistence across server restarts.*


![Figure 4: Archived 52-test pytest run screenshot (since expanded to 63 passing tests after adding parity and analysis tests).](D:\Hina\Semester 4\Computer Networks\Online Exam Server\F11_Screenshots\Full_Test_Suite_52_Passed_December_13.PNG)
*Figure 4: Archived 52-test pytest run screenshot (since expanded to 63 passing tests after adding parity and analysis tests).*


## 5. Experimental Setup and Methodology

All code execution and Windows tests ran on a single laptop with an Intel i5-1235U CPU, 8 GB physical RAM, Windows 11, Python 3.13.15 (.venv), and pytest 9.2.0. Load generation is driven by loadgen/loadgen.py, which supports configurable burst sizes/intervals, auto-save intervals, heartbeats, seeded slow-client and disconnect flags, optional source IPv4 binding, TCP_NODELAY toggling, --deadline-spike, --submit-spike (using threading.Barrier), --reconnect-and-resume, run IDs, and non-overwriting JSON export.

Hardware Safety Constraint: Following our pre-experiment safety rule, we implemented experiments/monitor_resources.py to verify available physical RAM before running stress tests. When checked on this machine, available RAM measured 1.081 GB (and 1.3 GB in the earlier idle baseline CSV), strictly below the 2.0 GB minimum threshold. Consequently, we did NOT run 2,000-client stress tests or five-repetition sweeps on this host, and no artificial or extrapolated results are presented as measured data.

Emulation vs. Real Exam Day: Localhost loopback runs omit physical NIC queuing, campus router buffers, real NAT table expiration, and distributed clock skew. Even inside our Linux namespace scripts (labnet/setup.sh and labnet/apply_netem.sh), symmetric netem delay approximates link RTT and packet loss on one host rather than separate student machines.


## 6. Results, Analysis, and Transport-Layer Evidence


### 6.1 Recorded Load-Generator and Server Metrics

Table 2 summarizes every genuinely recorded output log saved in results/ and the project root, parsed deterministically by experiments/analyze_results.py. Figure 5 plots the clean 5-client and 20-client runs alongside aggregate server shutdown metrics.


| Log File | Server Target | Clients (Succ/Tot) | Duration (s) | Throughput (cli/s) | Avg Client Lat (s) | Condition |
| --- | --- | --- | --- | --- | --- | --- |
| async_baseline_5.txt | Async :5001 | 5 / 5 | 10.3866 | 0.4814 | 10.3522 | TCP_NODELAY=0, 5 HB |
| threaded_baseline_5.txt | Threaded :5000 | 5 / 5 | 10.2166 | 0.4894 | 10.1791 | TCP_NODELAY=0, 5 HB |
| async_clean_20.txt | Async :5001 | 20 / 20 | 13.8443 | 1.4446 | 10.2206 | 0% disconnect/slow, 20 HB |
| threaded_clean_20.txt | Threaded :5000 | 20 / 20 | 13.9175 | 1.4370 | 10.2555 | 0% disconnect/slow, 20 HB |
| threaded_baseline_20.txt | Threaded :5000 | 16 / 20 | 20.4735 | 0.7815 | 12.4919 | 4 disconnects, 4 slow clients |
| tcp_nodelay_0_output.txt | Threaded :5000 | 1 / 1 | 10.2085 | 0.0980 | 10.2062 | Nagle enabled |
| tcp_nodelay_1_output.txt | Threaded :5000 | 1 / 1 | 10.1239 | 0.0988 | 10.1226 | Nagle disabled (~84 ms faster) |


![Figure 5: Recorded run duration and server shutdown request latency comparison between threaded and async servers.](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig3_latency_comparison.png)
*Figure 5: Recorded run duration and server shutdown request latency comparison between threaded and async servers.*

Aggregate server shutdown logs (async_server_metrics.txt and threaded_server_metrics.txt) show 100% request success across both runs: the async server processed 150 requests across 25 connections with 0 errors and an average request latency of 0.033937 s (max 0.281856 s), while the threaded server processed 318 requests across 55 connections with 0 errors and an average request latency of 0.058581 s (max 0.893990 s). Because these are single historical runs rather than five independent repetitions, no confidence intervals are claimed over them.

For deadline submission verification (E3), Figure 6 pairs the 3-client synchronized --submit-spike run (SUBMIT001–SUBMIT003: 3/3 SUBMIT_ACKs, 0.0177 s mean, 0.0319 s max) with direct SQLite verification of the persisted submissions and processed_requests rows. Figures 7 and 8 show the recorded single-client and multi-client TCP_NODELAY tests: disabling Nagle improved the 1-client run by 84.6 ms (10.1239 s vs 10.2085 s), whereas in the 3-client loopback run TCP_NODELAY=1 took 10.4077 s (6 heartbeats) vs 10.3207 s (5 heartbeats) with Nagle enabled—showing that single-run jitter and heartbeat timing outweigh small Nagle gains on zero-loss loopback.


![Figure 6: Three-client --submit-spike test (3/3 SUBMIT_ACKs, 0.0177 s mean) alongside SQLite submissions verification.](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig_submit_pair.png)
*Figure 6: Three-client --submit-spike test (3/3 SUBMIT_ACKs, 0.0177 s mean) alongside SQLite submissions verification.*


![Figure 7: Single-client TCP_NODELAY=0 (10.2085 s, left) vs. TCP_NODELAY=1 (10.1239 s, right).](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig_nagle_single_pair.png)
*Figure 7: Single-client TCP_NODELAY=0 (10.2085 s, left) vs. TCP_NODELAY=1 (10.1239 s, right).*


![Figure 8: Three-client TCP_NODELAY=1 (10.4077 s, left) vs. TCP_NODELAY=0 (10.3207 s, right).](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig_nagle_multi_pair.png)
*Figure 8: Three-client TCP_NODELAY=1 (10.4077 s, left) vs. TCP_NODELAY=0 (10.3207 s, right).*

Multi-source IPv4 validation in loadgen.py was also verified before finalization (F10_Screenshots/F10_01 through F10_07), confirming valid round-robin source IPv4 binding, rejection of malformed or duplicate IPs, rejection of IPv6 literals, and automatic OS source selection when --source-ips is omitted (Figure 9). Under Linux network namespace emulation (labnet/README.md), baseline RTT between cn-client (10.20.0.1) and cn-server (10.20.0.2) measured 0.098 ms with 0% loss, rising to 100.471 ms average RTT when apply_netem.sh applied 50 ms delay per direction.


![Figure 9: Load generator source IPv4 validation showing successful binding (left) and invalid IP rejection (right).](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig_source_ip_pair.png)
*Figure 9: Load generator source IPv4 validation showing successful binding (left) and invalid IP rejection (right).*


### 6.2 Transport-Layer Evaluation (Section 3.4 Items 1–8)


| Transport Item (Sec 3.4) | Implemented / Observed Evidence | Status & Pending Captures |
| --- | --- | --- |
| 1. Listen backlog & accept queue | Both servers set backlog=128; at 200 conn/s and 50 ms accept time L_accept ~10 (<128) | Linux nstat listen-overflow capture pending (labnet/capture_guide.md) |
| 2. SYN queue & backoff | RFC 6298 schedule 1s, 3s, 7s, 15s, 31s modeled in capacity_model.py | SYN-drop tcpdump capture pending Linux execution |
| 3. TIME_WAIT & port reuse | Persistent 1-socket-per-student model; client closes after SUBMIT; tcp_fin_timeout affects FIN_WAIT_2, not TIME_WAIT | ss -tan state time-wait kernel count pending Linux run |
| 4. Keep-alive vs heartbeat | SO_KEEPALIVE=1 (OS default ~7,210–7,875 s) paired with HEARTBEAT + IDLE=120s / READ=30s | Verified timeout behavior in test_threaded_timeout & test_async_connection_limit |
| 5. Nagle & delayed ACK | Servers set TCP_NODELAY=1; loadgen 1-client improved 84.6 ms; 3-client loopback mixed | Full Wireshark/tcpdump packet trace pending Linux labnet capture |
| 6. Socket buffers & flow control | 1-question PAPER payload fits easily in default OS socket buffers; async uses writer.drain() | Large multi-KB paper download under 2 Mbps netem pending |
| 7. Congestion control & loss | labnet/apply_netem.sh 50 0 verified 100.471 ms RTT vs 0.098 ms baseline | ss -ti cwnd/retransmissions under 2% mobile loss pending |
| 8. Connection reuse | Single persistent socket handles LOGIN, GET_PAPER, SAVEs, HEARTBEATs, SUBMIT; RESUME on drop | Verified end-to-end across both servers in test_server_parity_and_auth.py |


## 7. Analytical Capacity Model and Comparison (Section 4.4)

To evaluate 2,000-student behavior analytically without exceeding our laptop's memory safety limit, experiments/capacity_model.py implements all six equations from Section 4.4 using the observed server service latencies (W_async = 0.033937 s => mu = 29.47 req/s; W_threaded = 0.058581 s => mu = 17.07 req/s).


| Analytical Check | Formula / Input Assumption | Calculated Result | Comparison & Model Breakdown |
| --- | --- | --- | --- |
| Arrival & queue sizing | N=2000 over 60s (33.33/s) or 10s (200/s); accept ~50 ms, SYN ~20 ms RTT | L_accept = 1.67 (60s), 10.0 (10s); L_SYN = 4.0 (10s) | backlog=128 holds easily unless PBKDF2/GIL stalls the accept loop |
| Little's Law (L = lambda * W) | Steady: 2000 saves/30s + 2000 HB/30s = 133.33 req/s; Spike: 2000/5s = 400 req/s | Steady L = 4.53 (async), 7.81 (threaded); Spike L = 13.58 / 23.43 | Matches 20-client clean run (4.33 saves/s, max queue 0) |
| M/M/1 & M/M/c Capacity | mu_async = 29.47/s; c=8 steady (133.3/s), c=16 spike (400/s) | M/M/1 unstable at 133/s (rho=4.52); M/M/8 stable (W=35.0 ms) | Breaks down for SAVE/SUBMIT because SQLite WAL allows only 1 active writer |
| TIME_WAIT estimate | L_TW = lambda_conn * T_TW (60s Linux, 120s Windows) | Persistent: 33.3 sockets; Per-request: 8,000 (Linux) / 16,000 (Win) | Per-request hits Windows 136.5 conn/s port ceiling (16,384 / 120s) |
| SYN loss setup delay | Exponential RTO schedule (1, 2, 4, 8, 16 s) | E[extra] = +20.8 ms (p=2%), +55.6 ms (p=5%), +124.9 ms (p=10%) | Mean looks tiny, but individual affected clients stall 1–7 s |
| Dead-peer detection | OS SO_KEEPALIVE vs app timeouts | Linux 7,875 s / Win 7,210 s vs server IDLE=120 s / READ=30 s | Application timeouts reclaim dead sockets >60x faster than defaults |

The most instructive discrepancy between analytical queueing and SQLite behavior appears in M/M/c: while M/M/c predicts that 8–16 worker threads comfortably handle steady-state and deadline-spike request rates for CPU-parallel PBKDF2 logins, SQLite WAL permits only one write transaction at a time with synchronous=FULL fsync commits. Thus, real 2,000-student write scaling hits a disk-commit serialization wall well before CPU cores saturate. Likewise, TIME_WAIT sizing shows why persistent sockets are mandatory: per-request connections at 133.33 req/s reach 16,000 TIME_WAIT sockets under Windows' 120 s timer—virtually exhausting the 16,384-port ephemeral range (136.5 conn/s ceiling), whereas Linux's 28,232 ports over 60 s allow up to 470.5 conn/s.


## 8. Security Hardening and Side Effects

Passwords are salted with 16 random bytes and hashed using 200,000 iterations of PBKDF2-HMAC-SHA256, compared in constant time via hmac.compare_digest(). Session tokens are stored exclusively as SHA-256 digests. Every SQL query uses parameterized placeholders, framing enforces the 1 MiB ceiling, and post-submission saves are blocked in SQLite.

NAT Side Effect of Rate Limiting: To prevent shared campus labs from being locked out by one student's rapid retries, both servers switch the RateLimiter key from client IP (before authentication) to student_id (after LOGIN or RESUME), verified in test_nat_aware_rate_limit_isolation. However, pre-login requests from the same NAT IP still share one 10 req/s bucket—meaning a simultaneous 50-student lab login wave behind a single NAT gateway would trigger 'Rate limit exceeded' for some students until they retry.

Honest Security Limitations: Traffic is unencrypted plaintext JSON over TCP (no TLS), server_threaded.py binds to 0.0.0.0:5000, there is no per-account failed-login lockout counter, and isolated-lab SYN flood / slowloris stress tests were not run on Windows.


## 9. Trade-Off Discussion and Stakeholder Recommendations


### 9.1 Design Decisions Justified (Section 3.5)


| Decision Area (Sec 3.5) | Recommended Choice | What Was Traded Away |
| --- | --- | --- |
| 1. Concurrency model | server_async.py (V3) with asyncio.to_thread | Slightly more complex async/thread boundary vs simple Blocking MixIn, in exchange for lower mean latency (33.9 ms vs 58.6 ms) and a 200-slot wait queue |
| 2. Connection closure | Persistent connection; client closes after SUBMIT_ACK | Holds up to 2,000 open FDs on server, avoiding repeated handshakes and keeping TIME_WAIT on client machines |
| 3. Timeouts | IDLE_TIMEOUT=120s, READ_TIMEOUT=30s + HEARTBEAT | Holds genuinely silent idle sockets up to 2 minutes so poor mobile links are not prematurely dropped |
| 4. Rate & NAT limits | MAX_CONNECTIONS=2000; 10 req/s per student_id post-login | Pre-login NAT bursts share 10/s IP cap; recommend raising pre-login IP cap (e.g. 50/s) for large campus labs |
| 5. Flush policy | SQLite WAL + synchronous=FULL per-save commit | Higher per-write latency (~34–59 ms mean) in exchange for zero lost acknowledged answers across crashes |
| 6. Overload policy | Async queues 200 requests (5s timeout) before rejecting | Adds up to 5s wait latency under spike instead of failing fast like threaded RequestLimiter |
| 7. Reconnect storms | Exponential backoff + jitter in reconnect_and_resume() | Slightly slower individual recovery (~0.1–1.0 s) to avoid synchronized thundering-herd retries |


### 9.2 Recommended Configuration by Stakeholder Group


| Stakeholder | Recommended Parameter / Policy | Operational Justification |
| --- | --- | --- |
| Students | Persistent socket + RESUME + exponential backoff (0.1–1.0 s) | Recovers acknowledged answers after mobile drops without manual re-login |
| Exam Cell | SQLite WAL + synchronous=FULL + server remaining_time | Zero lost acknowledged answers and tamper-resistant exam clock |
| IT Security | PBKDF2 (200k iter), SHA-256 tokens, READ_TIMEOUT=30s, isolated lab | Prevents slow-header hangs and plaintext credential exposure outside lab |
| Network Admins | TCP_NODELAY=1, backlog=128 (tune somaxconn >= 512 on Linux) | Eliminates Nagle stalls and prevents handshake queue drops during bursts |
| Management & Helpdesk | server_async.py (:5001) + ServerMetrics shutdown counters | Lower memory/thread footprint on single commodity host with clear diagnostics |


## 10. Ethical Considerations, Limitations, and Lessons Learned

All load generation and network-emulation scripts are restricted strictly to localhost or isolated Linux network namespaces (cn-client/cn-server) with no external connectivity. No production or university network was ever targeted.

Clear Project Limitations: (1) 2,000-client live capacity is configured in limits.py but not empirically demonstrated because available RAM on the test laptop stayed at 1.08–1.39 GB (< 2 GB threshold); (2) 5-repetition Student's t runs, live --submit-spike scaling, under-load CPU/RAM logs, and Linux ss/nstat/.pcap traces remain pending execution on a higher-RAM Linux host; (3) EXAM_DEADLINE is process-relative (resets to +1 hour on restart) rather than stored in SQLite; and (4) the two servers share exam_server.db by default and must not run concurrently against it.

Lessons Learned: Splitting idle timeout (120 s) from mid-frame read timeout (30 s) cleanly handles slow-header stalls without punishing students reading a question; pairing request_id idempotency with WAL synchronous=FULL makes crash/reconnect recovery straightforward to verify; and hardware memory limits make honest separation between verified runs, pending runs, and analytical bounds essential.


## 11. References and Declaration of Tools and AI Assistance

- **1.** Eddy, W. (2022). RFC 9293: Transmission Control Protocol (TCP). IETF.
- **2.** Braden, R. (1989). RFC 1122: Requirements for Internet Hosts — Communication Layers. IETF.
- **3.** Paxson, V., Allman, M., Chu, J., & Sargent, M. (2011). RFC 6298: Computing TCP's Retransmission Timer. IETF.
- **4.** Allman, M., Paxson, V., & Blanton, E. (2009). RFC 5681: TCP Congestion Control. IETF.
- **5.** Eddy, W. (2007). RFC 4987: TCP SYN Flooding Attacks and Common Mitigations. IETF.
- **6.** Kurose, J., & Ross, K. Computer Networking: A Top-Down Approach (9th ed.). Pearson.
- **7.** SQLite Documentation. Write-Ahead Logging (WAL) and PRAGMA synchronous. https://www.sqlite.org/wal.html
Declaration of Tools and AI Assistance: Built with Python 3.13.15 standard library modules, pytest 9.2.0, pytest-asyncio 1.5.0, PowerShell audit scripts, and Linux ip netns / tc netem. AI coding and editing assistance was used to audit project coverage, add parity/analysis tests (test_server_parity_and_auth.py, test_experiments_analysis.py), build offline monitoring/analysis/capacity scripts, and format deliverables. All reported code behavior, 63 passing tests, and saved experiment figures were directly verified by running the project suite and scripts in this workspace.

