# D2 – Code Repository Verification and GitHub Push Guide

**Group Members:** Hina Ishtiaq (`SP25-BSE-149`) and Esha Ishfaq (`SP25-BSE-038`)  
**Workspace:** `D:\Hina\Semester 4\Computer Networks\Online Exam Server`

## 1. Verified Repository Configuration & Packaging

| Item | Path | Verification Result |
|---|---|---|
| Setup & Architecture Guide | [README.md](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/README.md) | Updated with accurate `63` test count, `requirements.txt`, `experiments/*.py`, and limitations |
| Dependency Manifest | [requirements.txt](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/requirements.txt) | Runtime uses Python 3.10+ stdlib only; tests use `pytest>=9.0`, `pytest-asyncio>=1.0` |
| Git Ignore Rules | [.gitignore](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/.gitignore) | Excludes `.venv/`, `__pycache__/`, `.pytest_cache/`, `exam_server.db*`, `*.backup`, `*_before_*`, `audit/`, submission folders |
| Pytest Config | [pytest.ini](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/pytest.ini) | Sets `testpaths = tests` and `asyncio_default_fixture_loop_scope = function` |
| Automated Tests & AST | [run_all.sh](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/run_all.sh), [audit_project.ps1](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/audit_project.ps1) | `63 passed in 8.98s`; `43 Python file(s)` AST syntax check passed |
| Verified Code Archive | [Online_Exam_Server_Final_NoDB_v6.zip](file:///D:/Hina/Semester%204/Computer%20Networks/Online_Exam%20Server/../Online_Exam_Server_Final_NoDB_v6.zip) | `84` entries, `84/84` SHA-256 matches, `0` excluded backups/DB files (`FAIL: 0` in audit) |

## 2. Clean GitHub Setup & Push Steps (Do Not Fake History)

Local Git has not been initialized yet and nothing has been pushed to GitHub. Run these commands only when ready to publish:

### Step A — Initial Code & Evidence Push (Hina Ishtiaq)
```powershell
Set-Location "D:\Hina\Semester 4\Computer Networks\Online Exam Server"
git init
git branch -M main
git config user.name "Hina Ishtiaq"
git config user.email "<YOUR_GITHUB_EMAIL>"

git add .gitignore requirements.txt pytest.ini README.md run_all.sh audit_project.ps1 SCREENSHOT_INVENTORY.md
git add protocol.py store.py session.py limits.py metrics.py server_threaded.py server_async.py create_load_students.py check_students.py
git add loadgen/loadgen.py tests/ experiments/ labnet/ results/ tcp_nodelay_0_output.txt tcp_nodelay_1_output.txt
git add E3_Screenshots/ F10_Screenshots/ F11_Screenshots/

git status   # Confirm exam_server.db, .venv, *.backup, and *_before_* are NOT staged
git commit -m "Implement threaded/async exam servers, durable WAL store, loadgen, and 63 tests"
git remote add origin <YOUR_GITHUB_REPO_URL>
git push -u origin main
```

### Step B — Documentation & Report Commits (Esha Ishfaq)
On Esha's machine (or with Esha's genuine Git author account after cloning the repository):
```bash
git clone <YOUR_GITHUB_REPO_URL>
cd Online-Exam-Server
git config user.name "Esha Ishfaq"
git config user.email "<ESHA_GITHUB_EMAIL>"
# Add/commit finalized proposal/report docs or review edits genuinely made by Esha
git add <ESHA_FILES>
git commit -m "Add finalized project proposal, report documentation, and review updates"
git push origin main
```
