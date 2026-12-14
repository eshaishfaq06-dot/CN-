import importlib.util
import json
import sys
import threading
import time
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, call
import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location(
    "exam_loadgen",
    ROOT / "loadgen" / "loadgen.py"
)
loadgen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loadgen)
def test_student_id_format_supports_numbers_above_999():
    assert f"{loadgen.CLIENT_PREFIX}{999:03d}" == "LOAD999"
    assert f"{loadgen.CLIENT_PREFIX}{1000:03d}" == "LOAD1000"
    assert f"{loadgen.CLIENT_PREFIX}{1001:03d}" == "LOAD1001"

def test_save_percentile_calculation():
    values = [1.0, 2.0, 3.0, 4.0]

    assert loadgen.calculate_percentile(values, 0.50) == 2.5
    assert loadgen.calculate_percentile(values, 0.95) == pytest.approx(3.85)
    assert loadgen.calculate_percentile(values, 0) == 1.0
    assert loadgen.calculate_percentile(values, 1) == 4.0
    assert loadgen.calculate_percentile([], 0.95) is None


def test_percentile_rejects_invalid_range():
    try:
        loadgen.calculate_percentile([1.0], 1.5)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid percentile was accepted")


def test_seeded_client_scenario_selection_is_reproducible():
    client_numbers = range(1, 101)

    first = loadgen.select_client_scenarios(
        client_numbers, 54321, 0.35, 0.20
    )
    second = loadgen.select_client_scenarios(
        client_numbers, 54321, 0.35, 0.20
    )

    assert first == second
    assert any(item["slow_client"] for item in first.values())
    assert any(item["random_disconnect"] for item in first.values())


def test_save_latency_statistics_cover_percentiles_and_stddev():
    values = [0.1, 0.2, 0.3, 0.5]
    stats = loadgen.calculate_save_latency_statistics(values)

    assert stats["sample_count"] == 4
    assert stats["mean_seconds"] == pytest.approx(0.275)
    assert stats["p50_seconds"] == pytest.approx(0.25)
    assert stats["p95_seconds"] == pytest.approx(0.47)
    assert stats["p99_seconds"] == pytest.approx(0.494)
    assert stats["maximum_seconds"] == 0.5
    assert stats["standard_deviation_seconds"] == pytest.approx(
        0.1707825127659933
    )

    single_sample = loadgen.calculate_save_latency_statistics([0.25])
    assert single_sample["standard_deviation_seconds"] is None


def test_experiment_report_uses_common_interval_for_throughput():
    args = SimpleNamespace(
        host="127.0.0.1",
        port=5000,
        source_ips=[],
        tcp_nodelay=0,
        clients=2,
        burst_size=2,
        burst_interval=1.2,
        autosave_interval=2.0,
        heartbeat_interval=5.0,
        disconnect_chance=0.1,
        slow_client_chance=0.1,
        slow_client_delay=3.0,
        deadline_spike=False,
        spike_clients=20,
        submit_spike=False,
        client_prefix="TEST",
        client_start=1
    )
    results = [
        {
            "client": "TEST001",
            "status": "SUCCESS",
            "slow_client": False,
            "random_disconnect": False,
            "save_latencies": [0.1, 0.2, 0.3],
            "elapsed_seconds": 1.5
        },
        {
            "client": "TEST002",
            "status": "FAILED",
            "slow_client": True,
            "random_disconnect": True,
            "save_latencies": [0.5],
            "elapsed_seconds": 0.7,
            "error": "simulated disconnect"
        }
    ]

    report = loadgen.build_experiment_report(
        "experiment-1",
        123,
        args,
        results,
        2.0,
        "2026-12-08T00:00:00+00:00",
        "2026-12-08T00:00:02+00:00"
    )

    assert report["run_id"] == "experiment-1"
    assert report["seed"] == 123
    assert report["summary"]["successful_clients"] == 1
    assert report["summary"]["failed_clients"] == 1
    assert report["summary"]["failure_rate"] == 0.5
    assert report["clients"][0]["save_ack_count"] == 3
    assert report["clients"][0]["save_latency_samples_seconds"] == [
        0.1, 0.2, 0.3
    ]
    assert report["clients"][1]["status"] == "FAILED"
    assert report["clients"][1]["elapsed_seconds"] == 0.7
    assert report["clients"][0]["save_ack_throughput_per_second"] == 1.5
    assert report["clients"][1]["save_ack_throughput_per_second"] == 0.5
    assert report["summary"][
        "jains_save_ack_throughput_fairness_index"
    ] == pytest.approx(0.8)
    assert "same common measurement interval" in report["summary"][
        "fairness_definition"
    ]


def test_json_export_refuses_to_overwrite_existing_file(tmp_path):
    output_path = tmp_path / "experiment.json"
    report = {"run_id": "first-run", "clients": []}

    loadgen.export_experiment_json(report, output_path)

    assert json.loads(output_path.read_text(encoding="utf-8")) == report

    with pytest.raises(FileExistsError):
        loadgen.export_experiment_json(
            {"run_id": "second-run"},
            output_path
        )

    assert json.loads(output_path.read_text(encoding="utf-8")) == report


def test_cli_exposes_reproducibility_and_json_options(monkeypatch, tmp_path):
    output_path = tmp_path / "results.json"
    monkeypatch.setattr(sys, "argv", [
        "loadgen.py",
        "--clients", "1",
        "--seed", "42",
        "--run-id", "trial-42",
        "--results-json", str(output_path)
    ])

    args = loadgen.configure_arguments()

    assert args.seed == 42
    assert args.run_id == "trial-42"
    assert args.results_json == output_path


def test_heartbeat_error_includes_server_response(monkeypatch):
    class FakeClient:
        def sendall(self, message):
            pass

    response = {"type": "ERROR", "message": "Rate limit exceeded"}
    monkeypatch.setattr(loadgen, "receive_message", lambda client: response)

    with pytest.raises(RuntimeError, match="Rate limit exceeded"):
        loadgen.send_heartbeat(FakeClient(), 4)


def test_worker_wait_is_interrupted_by_cancellation():
    cancel_event = threading.Event()
    timer = threading.Timer(0.02, cancel_event.set)
    timer.start()

    start = time.monotonic()
    try:
        try:
            loadgen.wait_for_worker(1, cancel_event)
        except RuntimeError as error:
            assert "cancelled" in str(error)
        else:
            raise AssertionError("Cancelled worker wait continued")
    finally:
        timer.cancel()

    assert time.monotonic() - start < 0.2


def test_join_worker_threads_has_global_timeout():
    threads = []

    for _ in range(2):
        thread = threading.Thread(
            target=time.sleep,
            args=(0.5,),
            daemon=True
        )
        thread.start()
        threads.append(thread)

    alive = loadgen.join_worker_threads(threads, timeout=0.05)

    assert alive
    assert len(alive) == 2


def test_partial_save_results_are_snapshotted():
    with loadgen.RESULT_LOCK:
        loadgen.RESULTS.clear()

    result = loadgen.register_client_result("LOAD001", False)
    loadgen.record_save_latency(result, 0.01)
    loadgen.record_save_latency(result, 0.02)
    loadgen.finish_client_result(result, {
        "status": "FAILED",
        "error": "disconnected"
    })

    snapshot = loadgen.snapshot_results()

    assert snapshot[0]["save_latencies"] == [0.01, 0.02]


def test_timed_out_worker_is_reported_without_late_success():
    with loadgen.RESULT_LOCK:
        loadgen.RESULTS.clear()

    result = loadgen.register_client_result("LOAD002", False)
    loadgen.record_save_latency(result, 0.03)
    loadgen.mark_client_timed_out(
        result,
        "Worker exceeded the 0.01-second overall deadline"
    )
    loadgen.finish_client_result(result, {
        "status": "SUCCESS",
        "latency": 1.0
    })

    snapshot = loadgen.snapshot_results()[0]

    assert snapshot["status"] == "FAILED"
    assert "overall deadline" in snapshot["error"]
    assert snapshot["save_latencies"] == [0.03]


def test_reconnect_and_resume_succeeds_and_returns_open_socket(monkeypatch):
    client = Mock()
    response = {
        "type": "RESUME_ACK",
        "student_id": "LOAD007",
        "answers": [{"question_id": 3, "answer": "B"}]
    }
    monkeypatch.setattr(
        loadgen, "create_client_connection", Mock(return_value=client)
    )
    monkeypatch.setattr(loadgen, "encode_message", lambda message: message)
    monkeypatch.setattr(loadgen, "receive_message", Mock(return_value=response))

    returned_client, returned_response, attempts = (
        loadgen.reconnect_and_resume(
            7, "session-token", "LOAD007", 3, "B"
        )
    )

    assert returned_client is client
    assert returned_response is response
    assert attempts == 1
    client.settimeout.assert_called_once_with(loadgen.SOCKET_TIMEOUT)
    client.sendall.assert_called_once_with({
        "type": "RESUME",
        "token": "session-token"
    })
    client.close.assert_not_called()


def test_reconnect_and_resume_retries_transient_connection_failure(monkeypatch):
    client = Mock()
    response = {
        "type": "RESUME_ACK",
        "student_id": "LOAD008",
        "answers": [{"question_id": 4, "answer": "C"}]
    }
    create_connection = Mock(
        side_effect=[ConnectionError("temporarily unavailable"), client]
    )
    wait = Mock()
    monkeypatch.setattr(
        loadgen, "create_client_connection", create_connection
    )
    monkeypatch.setattr(loadgen, "encode_message", lambda message: message)
    monkeypatch.setattr(loadgen, "receive_message", Mock(return_value=response))
    monkeypatch.setattr(loadgen, "wait_for_worker", wait)
    monkeypatch.setattr(loadgen.random, "uniform", Mock(return_value=0.05))

    returned_client, returned_response, attempts = (
        loadgen.reconnect_and_resume(
            8, "session-token", "LOAD008", 4, "C",
            max_attempts=2,
            initial_delay=0.1,
            max_delay=0.5
        )
    )

    assert returned_client is client
    assert returned_response is response
    assert attempts == 2
    create_connection.assert_has_calls([call(8), call(8)])
    wait.assert_called_once_with(0.05, None)


def test_reconnect_and_resume_retries_after_receive_timeout(monkeypatch):
    first_client = Mock()
    second_client = Mock()
    response = {
        "type": "RESUME_ACK",
        "student_id": "LOAD011",
        "answers": [{"question_id": 7, "answer": "D"}]
    }
    create_connection = Mock(side_effect=[first_client, second_client])
    wait = Mock()
    monkeypatch.setattr(
        loadgen, "create_client_connection", create_connection
    )
    monkeypatch.setattr(loadgen, "encode_message", lambda message: message)
    monkeypatch.setattr(
        loadgen,
        "receive_message",
        Mock(side_effect=[TimeoutError("receive timed out"), response])
    )
    monkeypatch.setattr(loadgen, "wait_for_worker", wait)
    monkeypatch.setattr(loadgen.random, "uniform", Mock(return_value=0.05))

    returned_client, returned_response, attempts = (
        loadgen.reconnect_and_resume(
            11, "session-token", "LOAD011", 7, "D",
            max_attempts=2
        )
    )

    assert first_client.close.call_count == 1
    assert returned_client is second_client
    assert returned_response is response
    assert attempts == 2
    create_connection.assert_has_calls([call(11), call(11)])
    wait.assert_called_once_with(0.05, None)


def test_reconnect_and_resume_stops_when_cancelled_during_retry(monkeypatch):
    cancel_event = threading.Event()
    create_connection = Mock(
        side_effect=ConnectionError("temporarily unavailable")
    )

    def cancel_before_retry(lower_bound, upper_bound):
        cancel_event.set()
        return 0

    monkeypatch.setattr(
        loadgen, "create_client_connection", create_connection
    )
    monkeypatch.setattr(loadgen.random, "uniform", cancel_before_retry)

    with pytest.raises(RuntimeError, match="Worker cancelled"):
        loadgen.reconnect_and_resume(
            12, "session-token", "LOAD012", 8, "A",
            cancel_event=cancel_event,
            max_attempts=3
        )

    create_connection.assert_called_once_with(12)


@pytest.mark.parametrize("retry_options", [
    {"max_attempts": 0},
    {"initial_delay": -0.1},
    {"initial_delay": 0.2, "max_delay": 0.1}
])
def test_reconnect_and_resume_rejects_invalid_retry_configuration(
    monkeypatch,
    retry_options
):
    create_connection = Mock()
    monkeypatch.setattr(
        loadgen, "create_client_connection", create_connection
    )

    with pytest.raises(ValueError):
        loadgen.reconnect_and_resume(
            13, "session-token", "LOAD013", 9, "B",
            **retry_options
        )

    create_connection.assert_not_called()


def test_reconnect_and_resume_does_not_retry_invalid_session(monkeypatch):
    client = Mock()
    create_connection = Mock(return_value=client)
    monkeypatch.setattr(
        loadgen, "create_client_connection", create_connection
    )
    monkeypatch.setattr(loadgen, "encode_message", lambda message: message)
    monkeypatch.setattr(
        loadgen,
        "receive_message",
        Mock(return_value={
            "type": "ERROR",
            "message": "Session invalid or expired"
        })
    )

    with pytest.raises(RuntimeError, match="Session invalid or expired"):
        loadgen.reconnect_and_resume(
            9, "expired-token", "LOAD009", 5, "A", max_attempts=3
        )

    create_connection.assert_called_once_with(9)
    client.close.assert_called_once()


def test_reconnect_and_resume_rejects_missing_saved_answer(monkeypatch):
    client = Mock()
    create_connection = Mock(return_value=client)
    monkeypatch.setattr(
        loadgen, "create_client_connection", create_connection
    )
    monkeypatch.setattr(loadgen, "encode_message", lambda message: message)
    monkeypatch.setattr(
        loadgen,
        "receive_message",
        Mock(return_value={
            "type": "RESUME_ACK",
            "student_id": "LOAD010",
            "answers": [{"question_id": 6, "answer": "A"}]
        })
    )

    with pytest.raises(RuntimeError, match="missing the saved answer"):
        loadgen.reconnect_and_resume(
            10, "session-token", "LOAD010", 6, "D"
        )

    create_connection.assert_called_once_with(10)
    client.close.assert_called_once()
