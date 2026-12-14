"""Analytical TCP and queueing capacity model for Assignment 3 Section 4.4."""

import json
import math
from pathlib import Path


def mm1_metrics(arrival_rate, service_rate):
    """Compute M/M/1 queue metrics; returns unstable indicator when rho >= 1."""
    rho = arrival_rate / service_rate
    if rho >= 1.0:
        return {
            "rho": round(rho, 4),
            "stable": False,
            "mean_response_time_s": None,
            "mean_in_system": None,
        }
    w = 1.0 / (service_rate - arrival_rate)
    l = rho / (1.0 - rho)
    return {
        "rho": round(rho, 4),
        "stable": True,
        "mean_response_time_s": round(w, 6),
        "mean_in_system": round(l, 4),
    }


def mmc_metrics(arrival_rate, service_rate, servers):
    """Compute Erlang-C (M/M/c) queue metrics."""
    c = servers
    rho = arrival_rate / (c * service_rate)
    if rho >= 1.0:
        return {
            "c": c,
            "rho": round(rho, 4),
            "stable": False,
            "p_wait": 1.0,
            "mean_response_time_s": None,
            "mean_in_system": None,
        }
    a = arrival_rate / service_rate
    sum_terms = sum((a ** k) / math.factorial(k) for k in range(c))
    last_term = ((a ** c) / math.factorial(c)) * (1.0 / (1.0 - rho))
    p0 = 1.0 / (sum_terms + last_term)
    p_wait = last_term * p0
    wq = p_wait / (c * service_rate * (1.0 - rho))
    w = wq + (1.0 / service_rate)
    l = arrival_rate * w
    return {
        "c": c,
        "rho": round(rho, 4),
        "stable": True,
        "p_wait": round(p_wait, 6),
        "mean_response_time_s": round(w, 6),
        "mean_in_system": round(l, 4),
    }


def expected_syn_setup_delay(loss_prob, rto_schedule=(1.0, 2.0, 4.0, 8.0, 16.0)):
    """
    Expected TCP setup delay when initial SYN is lost independently with probability p.
    With exponential backoff (1s, 2s, 4s...), cumulative delay after k losses is
    1s, 3s, 7s, 15s, 31s.
    """
    if not 0.0 <= loss_prob < 1.0:
        raise ValueError("loss_prob must be in [0, 1)")
    expected_extra = 0.0
    cum_wait = 0.0
    prob_reach = 1.0
    for step_wait in rto_schedule:
        prob_reach *= loss_prob
        cum_wait += step_wait
        expected_extra += prob_reach * (1.0 - loss_prob) * cum_wait
    return round(expected_extra, 6)


def compute_full_capacity_model():
    """Evaluate all Section 4.4 analytical capacity equations against repo config."""
    n_students = 2000

    # 1. Arrival & queue sizing (backlog=128 in server_threaded.py and server_async.py)
    burst_60s_rate = n_students / 60.0
    burst_10s_rate = n_students / 10.0
    # Suppose average accept service residence time ~10 ms (0.01s) or 50 ms under load
    accept_residence_s = 0.05
    syn_residence_rtt_s = 0.02  # typical campus/broadband handshake RTT

    # 2. Little's Law: steady state & deadline spike
    # Steady state: 2000 students saving every 30s + heartbeat every 30s
    steady_save_rate = n_students / 30.0
    steady_hb_rate = n_students / 30.0
    steady_total_rate = steady_save_rate + steady_hb_rate
    # Deadline spike: 2000 submits in 5s
    spike_rate = n_students / 5.0

    # Observed average request latencies from results/
    threaded_obs_w = 0.058581  # results/threaded_server_metrics.txt (318 reqs)
    async_obs_w = 0.033937     # results/async_server_metrics.txt (150 reqs)

    threaded_mu = 1.0 / threaded_obs_w
    async_mu = 1.0 / async_obs_w

    # 3. TIME_WAIT calculation
    # Persistent: 2000 connections once; Per-request: steady_total_rate = 133.33 req/s
    tw_duration_linux = 60.0
    tw_duration_windows = 120.0
    ephemeral_ports_linux = 28232   # 32768..60999
    ephemeral_ports_windows = 16384 # 49152..65535

    # 4. Dead-peer detection
    # Application timeout: IDLE_TIMEOUT=120s, READ_TIMEOUT=30s
    # Linux SO_KEEPALIVE defaults: 7200 + 9*75 = 7875s
    # Tuned SO_KEEPALIVE example: 60 + 4*10 = 100s

    return {
        "configured_limits": {
            "MAX_CONNECTIONS": 2000,
            "MAX_IN_FLIGHT_REQUESTS": 500,
            "ASYNC_MAX_WAITING_REQUESTS": 200,
            "ASYNC_QUEUE_TIMEOUT_S": 5,
            "LISTEN_BACKLOG": 128,
            "READ_TIMEOUT_S": 30,
            "IDLE_TIMEOUT_S": 120,
            "CLIENT_REQUEST_RATE_PER_S": 10,
        },
        "arrival_and_queue_sizing": {
            "burst_60s_arrival_rate_conn_s": round(burst_60s_rate, 4),
            "burst_10s_arrival_rate_conn_s": round(burst_10s_rate, 4),
            "expected_accept_queue_at_50ms_residence_60s": round(
                burst_60s_rate * accept_residence_s, 3
            ),
            "expected_accept_queue_at_50ms_residence_10s": round(
                burst_10s_rate * accept_residence_s, 3
            ),
            "expected_syn_queue_at_20ms_rtt_10s": round(
                burst_10s_rate * syn_residence_rtt_s, 3
            ),
            "configured_listen_backlog": 128,
        },
        "littles_law": {
            "steady_state_save_rate_req_s": round(steady_save_rate, 4),
            "steady_state_total_rate_req_s": round(steady_total_rate, 4),
            "steady_state_in_system_at_async_obs_latency": round(
                steady_total_rate * async_obs_w, 3
            ),
            "steady_state_in_system_at_threaded_obs_latency": round(
                steady_total_rate * threaded_obs_w, 3
            ),
            "deadline_spike_rate_req_s": round(spike_rate, 4),
            "deadline_spike_in_system_at_async_obs_latency": round(
                spike_rate * async_obs_w, 3
            ),
            "deadline_spike_in_system_at_threaded_obs_latency": round(
                spike_rate * threaded_obs_w, 3
            ),
            "observed_20_client_async_save_rate_req_s": round((20 * 3) / 13.8443, 4),
            "observed_20_client_threaded_save_rate_req_s": round((20 * 3) / 13.9175, 4),
        },
        "server_queue_models": {
            "observed_threaded_mu_req_s": round(threaded_mu, 4),
            "observed_async_mu_req_s": round(async_mu, 4),
            "mm1_async_at_20_req_s": mm1_metrics(20.0, async_mu),
            "mm1_async_at_steady_133_req_s": mm1_metrics(steady_total_rate, async_mu),
            "mmc_async_c8_at_steady_133_req_s": mmc_metrics(steady_total_rate, async_mu, 8),
            "mmc_async_c16_at_deadline_400_req_s": mmc_metrics(spike_rate, async_mu, 16),
            "note": (
                "Single-server M/M/1 saturates once arrival rate exceeds serialized "
                "SQLite WAL write/commit capacity (~29.5 req/s at observed 33.9 ms mean "
                "or ~17.1 req/s at 58.6 ms mean). M/M/c applies to CPU/thread concurrency "
                "(e.g. PBKDF2 logins across cores), but breaks down for SAVE/SUBMIT "
                "because SQLite WAL allows only one writer transaction at a time."
            ),
        },
        "time_wait": {
            "persistent_connections_2000_rate_conn_s": round(2000 / 3600.0, 4),
            "persistent_expected_time_wait_60s": round((2000 / 3600.0) * tw_duration_linux, 2),
            "per_request_steady_rate_conn_s": round(steady_total_rate, 2),
            "per_request_time_wait_60s": round(steady_total_rate * tw_duration_linux, 1),
            "per_request_time_wait_120s": round(steady_total_rate * tw_duration_windows, 1),
            "max_conn_rate_linux_28232_ports_60s": round(
                ephemeral_ports_linux / tw_duration_linux, 2
            ),
            "max_conn_rate_windows_16384_ports_120s": round(
                ephemeral_ports_windows / tw_duration_windows, 2
            ),
        },
        "syn_loss_setup_delay": {
            "p_0_00": expected_syn_setup_delay(0.0),
            "p_0_02_mobile": expected_syn_setup_delay(0.02),
            "p_0_05": expected_syn_setup_delay(0.05),
            "p_0_10": expected_syn_setup_delay(0.10),
            "schedule_cumulative_s": [0, 1, 3, 7, 15, 31],
        },
        "dead_peer_detection_s": {
            "linux_default_so_keepalive_s": 7200 + 9 * 75,
            "windows_default_so_keepalive_s": 7200 + 10 * 1,
            "server_idle_timeout_s": 120,
            "server_read_timeout_s": 30,
        },
    }


def main():
    model = compute_full_capacity_model()
    print(json.dumps(model, indent=2))


if __name__ == "__main__":
    main()
