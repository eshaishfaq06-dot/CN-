# Project Proposal: Transport-Layer Design, Load Testing, and Hardening of a Scalable Online-Exam Server

*Computer Networks (Assignment 3 — Deliverable D1)*

**Group Members: Hina Ishtiaq (SP25-BSE-149) and Esha Ishfaq (SP25-BSE-038)   |   Target Hardware: Single Commodity Laptop (8 GB RAM, Intel i5-1235U)**


## 1. Problem Statement

Running a timed online mid-term exam for up to 2,000 students on a single server is not just an application coding problem; most of the failure modes sit at the transport layer. Students connect from three very different networks at once: campus labs where dozens of PCs share one public IP behind NAT, home broadband, and cellular connections that experience higher delay and packet loss. Across the exam window, the server faces five distinct traffic patterns: an initial login burst within 10 to 60 seconds, steady periodic auto-saves and heartbeats, mid-exam disconnections where students reconnect and expect every acknowledged answer to still be there, a synchronized submit spike in the last 5 seconds before the deadline, and potential overload from slow clients or half-open connection floods.


## 2. Objectives and Scope

Our goal is to design, implement, test, and document a TCP-based exam service with two server concurrency models, a configurable load generator, and analytical capacity checks. Rather than assuming 2,000 live clients can run simultaneously on one 8 GB desktop machine, our scope keeps the 2,000-connection design ceiling in server limits while running safe controlled load tests within available RAM, supplemented by Linux namespace emulation (tc netem) and queuing calculations.

- **Application Protocol & Framing (F1–F2):** Define a 4-byte length-prefixed JSON protocol over TCP supporting LOGIN, RESUME, GET_PAPER, SAVE (with client sequence numbers), HEARTBEAT, and SUBMIT, returning server-authoritative remaining exam time in every reply.
- **Sessions, Idempotency & Durability (F3–F5):** Issue cryptographically random tokens at login, allow reconnect recovery via RESUME, deduplicate retried SAVE/SUBMIT requests with request_id tracking, and commit answers to SQLite WAL (synchronous=FULL) before returning an ACK.
- **Concurrency, Hardening & Load Testing (F6–F10):** Compare thread-per-connection (V1) against asyncio (V3), enforce timeouts and NAT-aware rate limits, expose server metrics, and simulate realistic client traffic with a configurable load generator.

## 3. Stakeholder-Requirement Matrix and Conflicts


| Stakeholder | Key Concern | Design Conflict | Planned Engineering Choice |
| --- | --- | --- | --- |
| Students | Quick login, zero lost answers, tolerance for mobile drops | Tight timeouts and IP limits cut off valid users | IDLE_TIMEOUT=120s, READ_TIMEOUT=30s, token RESUME, idempotent retries |
| Exam Cell / Invigilators | Authoritative exam clock and reliable final submission | Synchronous disk commits increase request latency | SQLite WAL with synchronous=FULL; server clock remaining_time in all replies |
| IT Security | Resist slow-client stalls, brute-force, and floods | Per-IP rate caps lock out shared-NAT campus labs | PBKDF2 passwords, SHA-256 session tokens, post-login per-student_id rate limits |
| Network Admins | Avoid saturating uplink or exhausting ports/buffers | More connections and larger buffers increase queuing | Persistent TCP socket per student, TCP_NODELAY=1, bounded limits |
| University Management | Low hardware cost on a single commodity server | Throwing hardware at load raises infrastructure cost | Evaluate asyncio event loop vs OS threads per connection |
| Helpdesk | Clear error messages and predictable failure modes | Complex kernel/app tuning is hard to diagnose | Explicit ERROR replies, shutdown ServerMetrics summary, documented defaults |


## 4. Proposed System Architecture

The system is split into small, testable Python modules (Python 3.10+ standard library for runtime, pytest for verification). Clients open one persistent TCP socket, frame JSON payloads through protocol.py, and connect either to server_threaded.py (port 5000, ThreadingMixIn) or server_async.py (port 5001, asyncio with blocking SQLite/PBKDF2 work offloaded via asyncio.to_thread). Overload control sits in limits.py, counters in metrics.py, session tokens in session.py, and durable SQLite persistence in store.py.


![Figure 1: Proposed modular architecture comparing threaded (V1) and asyncio (V3) server paths.](D:\Hina\Semester 4\Computer Networks\Online Exam Server\D4_Final_Report\figures\fig1_system_architecture.png)
*Figure 1: Proposed modular architecture comparing threaded (V1) and asyncio (V3) server paths.*


## 5. Methodology, Test Plan, and Expected Outcomes

Verification combines unit/integration tests using isolated temporary databases with controlled load experiments using loadgen.py and Linux network namespaces (labnet/setup.sh and tc netem). Planned experiments cover E1 (concurrency comparison), E2 (start burst), E3 (deadline submit spike), E4 (TIME_WAIT and connection reuse), E5 (disconnect/resume and crash recovery), E6 (campus, broadband, and mobile delay/loss profiles), E7 (isolated-lab overload/rate-limit checks), and E8 (TCP_NODELAY comparison). Where hardware allows five repetitions, we report means and Student's t 95% confidence intervals alongside analytical M/M/1, M/M/c, Little's Law, TIME_WAIT, and SYN-loss calculations.


| Risk | Impact | Mitigation |
| --- | --- | --- |
| Host RAM pressure (< 2 GB free on 8 GB laptop) | System freeze during large client runs | Check free RAM before runs; scale live tests safely and extrapolate analytically |
| NAT lab IP sharing | Single rate-limit key blocks entire lab | Rate-limit by IP only before login, then switch to student_id |
| SQLite write serialization | Contention during concurrent SAVEs/SUBMITs | WAL mode, short transactions, 10s lock timeout, asyncio.to_thread offloading |
| Unencrypted lab protocol | Plaintext TCP unsuitable for public internet | Run strictly on localhost or isolated lab namespaces; state limitation honestly |


## 6. Expected Outcomes and Work Division

Deliverables include the working threaded and async servers, a modular test suite, configurable load generator, isolated network-emulation scripts, processed experimental tables, an analytical capacity comparison, and the final report and live demo.


| Member | Roll Number | Planned Responsibility [Confirm Final Split] |
| --- | --- | --- |
| Hina Ishtiaq | SP25-BSE-149 | Core servers (threaded & async), protocol/store/session/limits/metrics modules, load generator, automated tests, analysis scripts, and technical evidence |
| Esha Ishfaq | SP25-BSE-038 | Written report drafting, stakeholder & RFC literature review, experimental table organization, consistency review, and viva preparation [Confirm exact tasks] |

