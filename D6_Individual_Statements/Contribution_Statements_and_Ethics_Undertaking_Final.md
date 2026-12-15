# D6 – Individual Contribution Statements and Ethics Undertaking

> **Action Required Before Submission:** Both group members must review their listed contributions below, adjust any wording to match their exact work, fill in the Date, and add handwritten or verified digital signatures.

---

## 1. Individual Contribution Statement — Member 1

- **Name:** Hina Ishtiaq
- **Roll Number:** `SP25-BSE-149`
- **Primary Responsibility:** Technical Implementation, Testing, Load Generation, and Evidence

### Contributions (`[Review / Confirm before signing]`)
- Designed and implemented the TCP framing layer (`protocol.py`), SQLite WAL durable storage (`store.py`), and session/resume logic (`session.py`).
- Implemented both server concurrency models (`server_threaded.py` and `server_async.py`), overload/NAT-aware rate limiters (`limits.py`), and server counters (`metrics.py`).
- Developed and refined the configurable TCP load generator (`loadgen/loadgen.py`), automated pytest suite (`tests/`, 63 passing tests), `labnet/` emulation scripts, and offline monitoring/analysis/capacity scripts (`experiments/`).
- Produced verified logs, screenshots, and the clean submission archive (`Online_Exam_Server_Final_NoDB_v6.zip`).

**Signature:** _______________________________ &nbsp;&nbsp;&nbsp;&nbsp; **Date:** ____________________

---

## 2. Individual Contribution Statement — Member 2

- **Name:** Esha Ishfaq
- **Roll Number:** `SP25-BSE-038`
- **Primary Responsibility:** Written Report, Proposal, Analysis Write-Up, and Submission Documentation

### Contributions (`[Review / Confirm exact tasks before signing]`)
- `[Confirm]` Prepared and reviewed the project proposal (`D1`), problem analysis, and stakeholder-requirement matrix.
- `[Confirm]` Conducted transport-layer RFC background research (RFC 9293, RFC 1122, RFC 6298, RFC 5681, RFC 4987) and compiled trade-off evaluations.
- `[Confirm]` Assembled and verified consistency of the final technical report (`D4`) against actual code, experimental logs, and capacity model outputs.
- `[Confirm]` Coordinated viva preparation and final deliverable packaging checks (`D5` / `D6`).

**Signature:** _______________________________ &nbsp;&nbsp;&nbsp;&nbsp; **Date:** ____________________

---

## 3. Group Ethics Undertaking (Assignment Section 2.4 & Section 11)

We, **Hina Ishtiaq (`SP25-BSE-149`)** and **Esha Ishfaq (`SP25-BSE-038`)**, hereby declare and undertake that:
1. All load testing, slow-client simulation, connection-limit testing, and network emulation developed for Assignment 3 were designed and executed **strictly inside isolated lab environments** (local loopback or isolated Linux network namespaces with no external connectivity).
2. None of the overload or flood-mitigation testing techniques in this repository have been or will be executed on any production server, university network, or external host.
3. All third-party libraries and AI-assisted drafting/coding support are honestly declared in Section 11 of the Final Report, and both group members understand and can explain the design, code, and experimental limits in the viva.

| Member Name | Roll Number | Signature | Date |
|---|---|---|---|
| Hina Ishtiaq | `SP25-BSE-149` | _________________________ | _____________ |
| Esha Ishfaq | `SP25-BSE-038` | _________________________ | _____________ |

