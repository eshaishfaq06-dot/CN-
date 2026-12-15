# D3 – Experiment Data Index and Verification Status

## 1. Folder Contents

- `raw_logs/`: Preserved original client logs (`async_baseline_5.txt`, `async_clean_20.txt`, `threaded_baseline_5.txt`, `threaded_baseline_20.txt`, `threaded_clean_20.txt`, `tcp_nodelay_0_output.txt`, `tcp_nodelay_1_output.txt`) and server shutdown metrics (`async_server_metrics.txt`, `threaded_server_metrics.txt`).
- `counters/`: Resource baseline CSV (`resource_usage.csv`).
- `processed/`: Generated from genuine raw data by `experiments/analyze_results.py` and `experiments/capacity_model.py` (`experiment_summary.csv`, `experiment_summary.json`, `capacity_model_output.json`).
- `pcaps/`: Empty on Windows (requires Linux/WSL2 `labnet/` + `tcpdump`; see [labnet/capture_guide.md](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/labnet/capture_guide.md)).

## 2. Recorded Experimental Measurements (Verified)

| Run File | Target | Total / Success / Failed | Duration (s) | Avg Client Latency (s) | Notes |
|---|---|---:|---:|---:|---|
| `async_baseline_5.txt` | `127.0.0.1:5001` | 5 / 5 / 0 | 10.3866 | 10.3522 | Nagle enabled (`TCP_NODELAY=0`), 5 heartbeats |
| `threaded_baseline_5.txt` | `127.0.0.1:5000` | 5 / 5 / 0 | 10.2166 | 10.1791 | Nagle enabled, 5 heartbeats |
| `async_clean_20.txt` | `127.0.0.1:5001` | 20 / 20 / 0 | 13.8443 | 10.2206 | 0% slow/disconnect, 20 heartbeats |
| `threaded_clean_20.txt` | `127.0.0.1:5000` | 20 / 20 / 0 | 13.9175 | 10.2555 | 0% slow/disconnect, 20 heartbeats |
| `threaded_baseline_20.txt` | `127.0.0.1:5000` | 20 / 16 / 4 | 20.4735 | 12.4919 | 4 simulated disconnects, 4 slow clients |
| `tcp_nodelay_0_output.txt` | `127.0.0.1:5000` | 1 / 1 / 0 | 10.2085 | 10.2062 | Single-client `TCP_NODELAY=0` |
| `tcp_nodelay_1_output.txt` | `127.0.0.1:5000` | 1 / 1 / 0 | 10.1239 | 10.1226 | Single-client `TCP_NODELAY=1` |

Aggregate server shutdown metrics:
- `async_server_metrics.txt`: 25 total connections, 0 rejected, 150/150 successful requests, 0 errors, max queue length 0, average request latency `0.033937 s`, max request latency `0.281856 s`.
- `threaded_server_metrics.txt`: 55 total connections, 0 rejected, 318/318 successful requests, 0 errors, max queue length 0, average request latency `0.058581 s`, max request latency `0.893990 s`.

Network emulation (`labnet/README.md`):
- Baseline (`cn-client` to `cn-server`): `0.098 ms` average RTT, `0%` packet loss.
- `apply_netem.sh 50 0` (50 ms per direction): `100.471 ms` average RTT, `0%` packet loss.

## 3. Pending Hardware-Blocked / Linux-Only Data

- **Live 5-repetition matrix, deadline-spike (`--submit-spike`), and under-load CPU/RAM captures:** Blocked on current Windows host because available physical RAM measured `1.081 GB` (< `2.0 GB` safety minimum).
- **Kernel `ss`, `nstat`, and `.pcap` packet captures:** Require running inside Linux/WSL2 namespaces per [labnet/capture_guide.md](file:///D:/Hina/Semester%204/Computer%20Networks/Online%20Exam%20Server/labnet/capture_guide.md).
