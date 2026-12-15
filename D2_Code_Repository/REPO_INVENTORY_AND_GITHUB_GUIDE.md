# D2 – Code Repository Inventory and GitHub Preparation Guide

## 1. Repository Readiness Summary

- **Runtime dependencies:** Python 3.10+ standard library only (`server_threaded.py`, `server_async.py`, `protocol.py`, `store.py`, `session.py`, `limits.py`, `metrics.py`, `loadgen/loadgen.py`, `experiments/*.py`).
- **Test dependencies:** Listed in [requirements.txt](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/requirements.txt) (`pytest>=9.0`, `pytest-asyncio>=1.0`).
- **Secrets & sensitive files:** Protected by [.gitignore](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/.gitignore) (`.venv/`, `exam_server.db*`, `*.backup`, `*_before_*`, `temp_account_test/`, `__pycache__/`, `.pytest_cache/`).
- **Verified offline test suite:** 63 tests in `tests/` (`test_protocol.py`, `test_session.py`, `test_limits.py`, `test_metrics.py`, `test_durable_ack.py`, `test_durable_ack_threaded.py`, `test_idempotency.py`, `test_crash_restart_durability.py`, `test_threaded_connection_limit.py`, `test_threaded_timeout.py`, `test_async_connection_limit.py`, `test_async_request_queue.py`, `test_loadgen_reliability.py`, `test_loadgen_reconnect_experiment.py`, `test_server_parity_and_auth.py`, `test_experiments_analysis.py`).

## 2. Tracked Files Intended for GitHub Push

Core modules & configuration:
- `protocol.py`, `store.py`, `session.py`, `limits.py`, `metrics.py`
- `server_threaded.py`, `server_async.py`
- `create_load_students.py`, `check_students.py`
- `README.md`, `requirements.txt`, `pytest.ini`, `.gitignore`, `run_all.sh`, `audit_project.ps1`
- `SCREENSHOT_INVENTORY.md`

Subdirectories:
- `loadgen/loadgen.py`
- `tests/` (all `test_*.py`, `conftest.py`, helper scripts, screenshots)
- `experiments/monitor_resources.py`, `experiments/analyze_results.py`, `experiments/capacity_model.py`, `experiments/resource_measurements/resource_usage.csv`
- `labnet/setup.sh`, `labnet/apply_netem.sh`, `labnet/cleanup.sh`, `labnet/README.md`, `labnet/capture_guide.md`
- `results/*.txt`, `tcp_nodelay_0_output.txt`, `tcp_nodelay_1_output.txt`
- `E3_Screenshots/`, `F10_Screenshots/`, `F11_Screenshots/`

*(Note: Exclude `server_async_before_queue.py`, `limits.py.backup`, `tests/test_limits.py.backup`, `loadgen/loadgen_before_*.py`, `audit_project_before_rebuild.ps1`, and `exam_server.db*` from the GitHub push; `.gitignore` already ignores backups and DB files, and you should not `git add` the `*_before_*` legacy snapshots.)*

## 3. Manual Git & GitHub Push Commands

Git was **not** initialized automatically and nothing has been pushed, preserving genuine authorship and commit history. Both group members can push genuine commits from their respective machines:

```powershell
Set-Location "D:\Hina\Semester 4\Computer Networks\Online Exam Server"
git init
git branch -M main
git status   # Verify exam_server.db, .venv, backups, and D1..D6 submission folders are excluded if desired
git add .gitignore requirements.txt pytest.ini README.md run_all.sh audit_project.ps1 SCREENSHOT_INVENTORY.md
git add protocol.py store.py session.py limits.py metrics.py server_threaded.py server_async.py create_load_students.py check_students.py
git add loadgen/loadgen.py tests/ experiments/ labnet/ results/ tcp_nodelay_0_output.txt tcp_nodelay_1_output.txt
git add E3_Screenshots/ F10_Screenshots/ F11_Screenshots/
git commit -m "Add Online Exam Server core implementation, tests, loadgen, and analysis scripts"
git remote add origin <YOUR_GITHUB_REPO_URL>
git push -u origin main
```

To show balanced commit history for C10, Member 2 should clone the repository on their machine, commit their genuine report/proposal/documentation contributions using their own Git author identity, and push before submission.
