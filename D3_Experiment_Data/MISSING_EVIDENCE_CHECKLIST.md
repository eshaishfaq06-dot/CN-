# D3 – Experiment Data Inventory and Missing Evidence Checklist

## 1. Included Raw Logs, Counters, Scripts, and Processed Outputs

| Category | File | Description |
|---|---|---|
| **Raw Loadgen Logs** | `raw_logs/async_baseline_5.txt` | Async server (`127.0.0.1:5001`), 5/5 clients succeeded, `10.3866 s` total, `10.3522 s` avg latency |
| **Raw Loadgen Logs** | `raw_logs/threaded_baseline_5.txt` | Threaded server (`127.0.0.1:5000`), 5/5 clients succeeded, `10.2166 s` total, `10.1791 s` avg latency |
| **Raw Loadgen Logs** | `raw_logs/async_clean_20.txt` | Async server, 20/20 clients succeeded (`0%` slow/disconnect), `13.8443 s` total, `10.2206 s` avg |
| **Raw Loadgen Logs** | `raw_logs/threaded_clean_20.txt` | Threaded server, 20/20 clients succeeded (`0%` slow/disconnect), `13.9175 s` total, `10.2555 s` avg |
| **Raw Loadgen Logs** | `raw_logs/threaded_baseline_20.txt` | Threaded server, 16/20 succeeded (4 seeded disconnects, 4 slow), `20.4735 s` total |
| **Raw Loadgen Logs** | `raw_logs/tcp_nodelay_0_output.txt`, `tcp_nodelay_1_output.txt` | 1-client Nagle comparison (`10.2085 s` enabled vs `10.1239 s` disabled) |
| **Server Metrics** | `raw_logs/async_server_metrics.txt` | Shutdown summary: 25 conns, 150/150 reqs, `0.033937 s` avg latency, `0.281856 s` max |
| **Server Metrics** | `raw_logs/threaded_server_metrics.txt` | Shutdown summary: 55 conns, 318/318 reqs, `0.058581 s` avg latency, `0.893990 s` max |
| **Resource Baseline** | `counters/resource_usage.csv` | Idle-only baseline row (`2026-12-13 17:49:59`, `5%` CPU, `1.3 GB` free RAM) |
| **Processed Data** | `processed/experiment_summary.csv`, `experiment_summary.json` | Deterministic summaries parsed by `experiments/analyze_results.py` |
| **Capacity Model** | `processed/capacity_model_output.json` | All 6 Section 4.4 analytical calculations computed by `experiments/capacity_model.py` |
| **Analysis Scripts** | `../experiments/analyze_results.py`, `capacity_model.py`, `monitor_resources.py` | Student's t 95% CI, log parsing, queueing/TCP math, and `< 2 GB` RAM safety monitor |

## 2. Missing Evidence Checklist (Not Fabricated — Pending Execution)

- [ ] **Five independent repetitions per configuration (`C4` / Sec 4.2):** Existing logs are single baseline runs; 5-repetition Student's t 95% CI runs were blocked by `< 2.0 GB` available RAM (`1.081 GB` measured on 2026-12-14).
- [ ] **Large-scale concurrency & `--submit-spike` sweeps:** Only 3-client `--submit-spike` (`E3_01` screenshot) and 20-client steady runs exist; 100–2,000 client runs were not executed under the 2 GB RAM safety rule.
- [ ] **Under-load CPU and RAM CSV rows:** `counters/resource_usage.csv` contains idle baseline only; run `experiments/monitor_resources.py --phase "Under load"` during a live run on a machine with `>= 2.0 GB` free RAM.
- [ ] **Kernel socket counters (`ss`, `nstat`) and `.pcap` captures (`C5` / `D3`):** `pcaps/` is empty on Windows. Execute `labnet/setup.sh` and `labnet/capture_guide.md` inside Linux or WSL2 to capture `tcpdump`, `ss -tan state time-wait`, `ss -ti`, and `nstat -a`.
- [ ] **Isolated-lab SYN-cookie / slow-client stress test (`E7`):** Requires Linux `labnet/` namespace isolation (`cn-client` -> `cn-server`).
