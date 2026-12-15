# D6 – Individual Contribution Statements and Ethics Undertaking

> **IMPORTANT:** Do not submit with blank placeholders. Both group members must review, confirm/adjust their actual task descriptions, fill in Name, Roll Number, Date, and sign in person.

---

## Part A: Member 1 Contribution Statement

- **Name:** `[INSERT MEMBER 1 FULL NAME]`
- **Roll Number:** `SP25-BSE-149` *(verified in course folder; please confirm)*
- **Primary Responsibility:** Coding, Protocol & Server Architecture, Testing, Load Generator, and Technical Evidence

### Confirmed Technical Contributions (Verify Against Git History & Local Workspace)
1. Implemented TCP framing (`protocol.py`), SQLite WAL durable storage (`store.py`), and session/resume management (`session.py`).
2. Implemented both server concurrency models (`server_threaded.py` and `server_async.py`), overload/rate/connection limiters (`limits.py`), and observability counters (`metrics.py`).
3. Developed and refined the configurable client simulator (`loadgen/loadgen.py`) with burst arrival, auto-saves, heartbeats, seeded disconnects/slow clients, source IPv4 binding, `TCP_NODELAY` toggle, deadline/submit spikes, reconnect/resume verification, and JSON export.
4. Built automated test suite (`tests/`), isolated Linux network-emulation scripts (`labnet/`), resource/analysis/capacity scripts (`experiments/`), and verification/audit packaging (`audit_project.ps1`).

**Signature:** ___________________________ &nbsp;&nbsp;&nbsp; **Date:** _______________

---

## Part B: Member 2 Contribution Statement

- **Name:** `[INSERT MEMBER 2 FULL NAME]`
- **Roll Number:** `[INSERT MEMBER 2 ROLL NUMBER]`
- **Primary Responsibility:** Written Report, Literature/RFC Review, Proposal & Analysis Documentation

### Contributions (Confirm Exact Tasks Completed by Member 2)
1. `[CONFIRM]` Problem analysis, stakeholder-requirement matrix, and D1 project proposal drafting.
2. `[CONFIRM]` Transport-layer background research (RFC 9293, RFC 1122, RFC 6298, RFC 5681, RFC 4987) and analytical capacity write-up.
3. `[CONFIRM]` Compiling experimental tables/figures, trade-off evaluation, and finalizing the D4 written report.
4. `[CONFIRM]` Demo coordination and individual viva preparation for architecture, protocol, and experimental findings.

**Signature:** ___________________________ &nbsp;&nbsp;&nbsp; **Date:** _______________

---

## Part C: Ethics Undertaking (Required by Assignment Section 2.4 & Section 11)

We, the undersigned students, hereby undertake that:
1. All security hardening, overload, slow-client, and network-emulation experiments designed or executed for this assignment are conducted **strictly inside isolated lab environments** (local loopback or isolated Linux network namespaces/Docker networks with no external connectivity).
2. None of the load-generation, flood, or slow-client techniques implemented in this project have been or will be used against any production server, university infrastructure, or external network.
3. All third-party tools, libraries, and AI-assisted drafting or coding support used in the project are honestly declared in the final report, and all core server logic is understood and explainable by each group member during the viva.

**Member 1 Name & Roll No:** ___________________________ &nbsp; **Signature:** _______________ &nbsp; **Date:** _________

**Member 2 Name & Roll No:** ___________________________ &nbsp; **Signature:** _______________ &nbsp; **Date:** _________
