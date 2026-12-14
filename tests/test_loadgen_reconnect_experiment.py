import importlib.util
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location(
    "exam_loadgen_reconnect_experiment",
    ROOT / "loadgen" / "loadgen.py"
)
loadgen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loadgen)


def test_reconnect_experiment_is_disabled_by_default(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["loadgen.py"])
    assert loadgen.configure_arguments().reconnect_and_resume is False

    monkeypatch.setattr(
        sys, "argv", ["loadgen.py", "--reconnect-and-resume"]
    )
    assert loadgen.configure_arguments().reconnect_and_resume is True


def test_reconnect_and_submit_spike_flags_are_rejected(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "loadgen.py",
        "--reconnect-and-resume",
        "--submit-spike"
    ])

    with pytest.raises(SystemExit) as error:
        loadgen.configure_arguments()

    assert error.value.code == 2
    assert "active, unsubmitted exam session" in capsys.readouterr().err


def test_exam_client_resumes_after_saves_and_closes_both_sockets(monkeypatch):
    original_client = MagicMock()
    original_client.__enter__.return_value = original_client
    original_client.closed = False

    def close_original():
        original_client.closed = True

    original_client.close.side_effect = close_original
    original_client.__exit__.side_effect = lambda *args: (
        original_client.close()
    )

    resumed_client = MagicMock()
    response = {
        "type": "RESUME_ACK",
        "student_id": "LOAD044",
        "answers": [{"question_id": 1, "answer": "Test answer 12"}]
    }
    cancel_event = threading.Event()
    result_record = {"slow_client": False, "status": "RUNNING"}
    finish_result = Mock(
        side_effect=lambda record, values: record.update(values)
    )

    def reconnect(*args):
        assert original_client.closed
        return resumed_client, response, 2

    def skip_heartbeat_wait(
        client,
        wait_seconds,
        next_heartbeat,
        heartbeat_sequence,
        heartbeat_count,
        event
    ):
        return next_heartbeat, heartbeat_sequence, heartbeat_count

    monkeypatch.setattr(
        loadgen, "create_client_connection", Mock(return_value=original_client)
    )
    monkeypatch.setattr(loadgen, "encode_message", lambda message: message)
    monkeypatch.setattr(
        loadgen,
        "receive_message",
        Mock(side_effect=[
            {"type": "LOGIN_ACK", "token": "session-token"},
            {"type": "PAPER"},
            {"type": "ACK", "sequence_number": 10},
            {"type": "ACK", "sequence_number": 11},
            {"type": "ACK", "sequence_number": 12}
        ])
    )
    monkeypatch.setattr(
        loadgen,
        "wait_with_heartbeats",
        Mock(side_effect=skip_heartbeat_wait)
    )
    monkeypatch.setattr(loadgen, "record_save_latency", Mock())
    monkeypatch.setattr(loadgen, "finish_client_result", finish_result)
    reconnect_mock = Mock(side_effect=reconnect)
    monkeypatch.setattr(loadgen, "reconnect_and_resume", reconnect_mock)

    loadgen.exam_client(
        44,
        result_record=result_record,
        cancel_event=cancel_event,
        disconnect_selected=False,
        reconnect_and_resume_enabled=True
    )

    reconnect_mock.assert_called_once_with(
        44,
        "session-token",
        "LOAD044",
        1,
        "Test answer 12",
        cancel_event
    )
    assert original_client.closed
    resumed_client.close.assert_called_once()
    assert result_record["status"] == "SUCCESS"

    sent_messages = [
        call.args[0] for call in original_client.sendall.call_args_list
    ]
    saved_requests = [
        message for message in sent_messages
        if isinstance(message, dict) and message.get("type") == "SAVE"
    ]
    assert [message["client_seq"] for message in saved_requests] == [
        10, 11, 12
    ]
    assert [message["request_id"] for message in saved_requests] == [
        "LOAD044-SAVE-10",
        "LOAD044-SAVE-11",
        "LOAD044-SAVE-12"
    ]
