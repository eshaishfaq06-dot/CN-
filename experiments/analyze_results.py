"""Parse saved experiment outputs and compute summary & confidence intervals."""

import argparse
import csv
import json
import math
import re
import statistics
from pathlib import Path


# Exact two-tailed 95% Student's t critical values (alpha = 0.05) for df = 1..30
STUDENT_T_95 = {
    1: 12.7062,
    2: 4.3027,
    3: 3.1824,
    4: 2.7764,
    5: 2.5706,
    6: 2.4469,
    7: 2.3646,
    8: 2.3060,
    9: 2.2622,
    10: 2.2281,
    11: 2.2010,
    12: 2.1788,
    13: 2.1604,
    14: 2.1448,
    15: 2.1314,
    16: 2.1199,
    17: 2.1098,
    18: 2.1009,
    19: 2.0930,
    20: 2.0860,
    21: 2.0796,
    22: 2.0739,
    23: 2.0687,
    24: 2.0639,
    25: 2.0595,
    26: 2.0555,
    27: 2.0518,
    28: 2.0484,
    29: 2.0452,
    30: 2.0423,
}


def get_t_critical_95(sample_count):
    """Return Student's t critical value for two-sided 95% CI."""
    if sample_count < 2:
        return None
    df = sample_count - 1
    if df in STUDENT_T_95:
        return STUDENT_T_95[df]
    return 1.96


def summarize_independent_runs(values):
    """
    Compute mean, sample stdev, and Student's t 95% CI over independent run-level values.
    Never pool per-request events as independent repetitions.
    """
    clean = [float(v) for v in values if v is not None]
    n = len(clean)
    if n == 0:
        return {
            "n": 0,
            "mean": None,
            "stdev": None,
            "ci95_half_width": None,
            "ci95_low": None,
            "ci95_high": None,
        }
    mean_val = statistics.mean(clean)
    if n < 2:
        return {
            "n": n,
            "mean": mean_val,
            "stdev": None,
            "ci95_half_width": None,
            "ci95_low": None,
            "ci95_high": None,
        }
    stdev_val = statistics.stdev(clean)
    t_crit = get_t_critical_95(n)
    half_width = t_crit * (stdev_val / math.sqrt(n))
    return {
        "n": n,
        "mean": mean_val,
        "stdev": stdev_val,
        "ci95_half_width": half_width,
        "ci95_low": mean_val - half_width,
        "ci95_high": mean_val + half_width,
    }


def read_text_auto(path):
    """Read UTF-8 (with optional BOM) or UTF-16 PowerShell-redirected text logs."""
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def parse_loadgen_text_log(path):
    """Parse a saved text output file produced by loadgen.py."""
    text = read_text_auto(path)

    def extract(pattern, cast=str):
        match = re.search(pattern, text)
        return cast(match.group(1)) if match else None

    target = extract(r"Connecting to server:\s*([^\r\n]+)")
    tcp_nodelay = extract(r"TCP_NODELAY:\s*(\d+)", int)
    total_clients = extract(r"Total clients:\s*(\d+)", int)
    successful_clients = extract(r"Successful clients:\s*(\d+)", int)
    failed_clients = extract(r"Failed clients:\s*(\d+)", int)
    slow_clients = extract(r"Slow clients selected:\s*(\d+)", int)
    heartbeats = extract(r"Total acknowledged heartbeats:\s*(\d+)", int)
    total_time = extract(r"Total test time:\s*([0-9.]+)\s*seconds", float)
    avg_client_latency = extract(
        r"Average client latency:\s*([0-9.]+)\s*seconds", float
    )
    max_client_latency = extract(
        r"Maximum client latency:\s*([0-9.]+)\s*seconds", float
    )
    save_ops = extract(r"Acknowledged SAVE operations:\s*(\d+)", int)
    mean_save = extract(r"Mean SAVE response time:\s*([0-9.]+)\s*seconds", float)
    p95_save = extract(r"p95 SAVE response time:\s*([0-9.]+)\s*seconds", float)
    p99_save = extract(r"p99 SAVE response time:\s*([0-9.]+)\s*seconds", float)
    fairness = extract(
        r"Jain's SAVE ACK throughput fairness index:\s*([0-9.]+)", float
    )

    client_throughput = (
        round(successful_clients / total_time, 4)
        if successful_clients is not None and total_time and total_time > 0
        else None
    )

    return {
        "source_file": Path(path).name,
        "target": target,
        "tcp_nodelay": tcp_nodelay,
        "total_clients": total_clients,
        "successful_clients": successful_clients,
        "failed_clients": failed_clients,
        "slow_clients": slow_clients,
        "total_heartbeats": heartbeats,
        "total_time_seconds": total_time,
        "client_throughput_per_sec": client_throughput,
        "avg_client_latency_seconds": avg_client_latency,
        "max_client_latency_seconds": max_client_latency,
        "acknowledged_saves": save_ops,
        "mean_save_latency_seconds": mean_save,
        "p95_save_latency_seconds": p95_save,
        "p99_save_latency_seconds": p99_save,
        "jains_fairness_index": fairness,
    }


def parse_server_metrics_text(path):
    """Parse a saved server_metrics.txt file."""
    text = read_text_auto(path)

    def extract(pattern, cast=str):
        match = re.search(pattern, text)
        return cast(match.group(1)) if match else None

    return {
        "source_file": Path(path).name,
        "total_connections": extract(r"Total connections:\s*(\d+)", int),
        "rejected_connections": extract(r"Rejected connections:\s*(\d+)", int),
        "total_requests": extract(r"Total requests:\s*(\d+)", int),
        "successful_requests": extract(r"Successful requests:\s*(\d+)", int),
        "failed_requests": extract(r"Failed requests:\s*(\d+)", int),
        "total_errors": extract(r"Total errors:\s*(\d+)", int),
        "maximum_queue_length": extract(r"Maximum queue length:\s*(\d+)", int),
        "average_request_latency_seconds": extract(
            r"Average request latency:\s*([0-9.]+)\s*seconds", float
        ),
        "maximum_request_latency_seconds": extract(
            r"Maximum request latency:\s*([0-9.]+)\s*seconds", float
        ),
    }


def parse_loadgen_json_report(path):
    """Parse a JSON report exported by loadgen.py --results-json."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    summary = data.get("summary", {})
    save_stats = summary.get("save_latency_statistics", {})
    interval = data.get("measurement_interval", {}).get("seconds")
    succ = summary.get("successful_clients")
    cfg = data.get("configuration", {})
    return {
        "source_file": Path(path).name,
        "run_id": data.get("run_id"),
        "seed": data.get("seed"),
        "target": f"{cfg.get('host')}:{cfg.get('port')}",
        "tcp_nodelay": cfg.get("tcp_nodelay"),
        "total_clients": summary.get("total_clients"),
        "successful_clients": succ,
        "failed_clients": summary.get("failed_clients"),
        "total_time_seconds": interval,
        "client_throughput_per_sec": (
            round(succ / interval, 4) if succ is not None and interval else None
        ),
        "acknowledged_saves": summary.get("acknowledged_save_operations"),
        "mean_save_latency_seconds": save_stats.get("mean_seconds"),
        "p95_save_latency_seconds": save_stats.get("p95_seconds"),
        "p99_save_latency_seconds": save_stats.get("p99_seconds"),
        "jains_fairness_index": summary.get(
            "jains_save_ack_throughput_fairness_index"
        ),
    }


def collect_project_results(project_root):
    """Collect all existing text and JSON experiment outputs in the workspace."""
    project_root = Path(project_root)
    results_dir = project_root / "results"
    loadgen_runs = []
    server_metrics = []

    if results_dir.exists():
        for txt_path in sorted(results_dir.glob("*.txt")):
            if "server_metrics" in txt_path.name:
                server_metrics.append(parse_server_metrics_text(txt_path))
            else:
                loadgen_runs.append(parse_loadgen_text_log(txt_path))

    for root_txt in (
        project_root / "tcp_nodelay_0_output.txt",
        project_root / "tcp_nodelay_1_output.txt",
    ):
        if root_txt.exists():
            loadgen_runs.append(parse_loadgen_text_log(root_txt))

    for json_path in sorted(project_root.glob("results/**/*.json")):
        loadgen_runs.append(parse_loadgen_json_report(json_path))

    return {
        "loadgen_runs": loadgen_runs,
        "server_metrics": server_metrics,
    }


def export_summary_csv(rows, output_path):
    """Export parsed run summaries to CSV."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Analyze saved exam-server experiment outputs."
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
    )
    parser.add_argument("--csv-out", type=Path, default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    summary = collect_project_results(args.project_root)

    print("=== LOADGEN RUNS FOUND ===")
    for row in summary["loadgen_runs"]:
        print(
            f"{row['source_file']}: target={row['target']} "
            f"clients={row['successful_clients']}/{row['total_clients']} "
            f"failed={row['failed_clients']} time={row['total_time_seconds']}s "
            f"avg_lat={row.get('avg_client_latency_seconds')}s "
            f"nodelay={row['tcp_nodelay']}"
        )

    print("\n=== SERVER METRICS FOUND ===")
    for row in summary["server_metrics"]:
        print(
            f"{row['source_file']}: conns={row['total_connections']} "
            f"reqs={row['successful_requests']}/{row['total_requests']} "
            f"avg_req_lat={row['average_request_latency_seconds']}s "
            f"max_req_lat={row['maximum_request_latency_seconds']}s"
        )

    if args.csv_out and summary["loadgen_runs"]:
        export_summary_csv(summary["loadgen_runs"], args.csv_out)
        print(f"\nExported CSV summary to {args.csv_out}")

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Exported JSON summary to {args.json_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
