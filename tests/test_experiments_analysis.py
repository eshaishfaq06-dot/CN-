import csv
import math
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.analyze_results import (
    collect_project_results,
    get_t_critical_95,
    summarize_independent_runs,
)
from experiments.capacity_model import (
    compute_full_capacity_model,
    expected_syn_setup_delay,
    mm1_metrics,
    mmc_metrics,
)
from experiments.monitor_resources import (
    collect_sample,
    get_available_ram_gb,
    write_samples,
)


def test_student_t_confidence_interval_for_five_runs():
    values = [10.0, 10.2, 9.8, 10.1, 9.9]
    stats = summarize_independent_runs(values)
    assert stats["n"] == 5
    assert math.isclose(stats["mean"], 10.0, rel_tol=1e-6)
    assert get_t_critical_95(5) == 2.7764
    assert stats["ci95_low"] < stats["mean"] < stats["ci95_high"]


def test_collect_project_results_reads_saved_outputs():
    summary = collect_project_results(PROJECT_ROOT)
    names = {row["source_file"] for row in summary["loadgen_runs"]}
    assert "async_baseline_5.txt" in names
    assert "threaded_clean_20.txt" in names
    assert "tcp_nodelay_0_output.txt" in names
    metric_names = {row["source_file"] for row in summary["server_metrics"]}
    assert "async_server_metrics.txt" in metric_names
    assert "threaded_server_metrics.txt" in metric_names


def test_capacity_model_outputs():
    model = compute_full_capacity_model()
    assert model["arrival_and_queue_sizing"]["burst_60s_arrival_rate_conn_s"] > 33.0
    assert model["time_wait"]["per_request_time_wait_60s"] > model["time_wait"]["persistent_expected_time_wait_60s"]
    assert expected_syn_setup_delay(0.0) == 0.0
    assert expected_syn_setup_delay(0.1) > 0.1
    assert mm1_metrics(5.0, 20.0)["stable"] is True
    assert mm1_metrics(25.0, 20.0)["stable"] is False
    assert mmc_metrics(15.0, 10.0, 2)["stable"] is True


def test_monitor_resources_writes_csv_safely(tmp_path):
    ram = get_available_ram_gb()
    assert ram > 0
    sample = collect_sample("unit-test", "Idle baseline", window_seconds=0.05)
    assert sample["Run_ID"] == "unit-test"
    assert sample["Phase"] == "Idle baseline"
    assert 0.0 <= sample["CPU_Load_Percent"] <= 100.0

    csv_path = tmp_path / "monitor.csv"
    write_samples([sample], csv_path, append=False)
    with pytest.raises(FileExistsError):
        write_samples([sample], csv_path, append=False)

    write_samples([sample], csv_path, append=True)
    with csv_path.open("r", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
