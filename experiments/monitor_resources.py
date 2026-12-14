"""Lightweight cross-platform CPU and RAM monitor for exam server experiments."""

import argparse
import csv
import ctypes
import os
import sys
import time
from datetime import datetime
from pathlib import Path


DEFAULT_OUTPUT = (
    Path(__file__).resolve().parent
    / "resource_measurements"
    / "resource_monitor_log.csv"
)


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _FileTime(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_ulong),
        ("dwHighDateTime", ctypes.c_ulong),
    ]


def _filetime_to_int(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def get_available_ram_gb():
    """Return actual available physical RAM in GiB."""
    if os.name == "nt":
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise OSError("GlobalMemoryStatusEx failed")
        return round(status.ullAvailPhys / (1024 ** 3), 3)

    meminfo = Path("/proc/meminfo").read_text(encoding="utf-8")
    for line in meminfo.splitlines():
        if line.startswith("MemAvailable:"):
            kb = int(line.split()[1])
            return round(kb / (1024 ** 2), 3)
    raise OSError("MemAvailable not found in /proc/meminfo")


def _read_cpu_times():
    if os.name == "nt":
        idle = _FileTime()
        kernel = _FileTime()
        user = _FileTime()
        ok = ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle),
            ctypes.byref(kernel),
            ctypes.byref(user),
        )
        if not ok:
            raise OSError("GetSystemTimes failed")
        idle_val = _filetime_to_int(idle)
        total_val = _filetime_to_int(kernel) + _filetime_to_int(user)
        return idle_val, total_val

    first_line = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
    parts = [int(value) for value in first_line.split()[1:]]
    idle_val = parts[3] + (parts[4] if len(parts) > 4 else 0)
    total_val = sum(parts)
    return idle_val, total_val


def measure_cpu_percent(window_seconds=0.5):
    """Measure real system-wide CPU utilization over a short sampling window."""
    idle_1, total_1 = _read_cpu_times()
    time.sleep(max(0.05, window_seconds))
    idle_2, total_2 = _read_cpu_times()

    total_delta = total_2 - total_1
    idle_delta = idle_2 - idle_1
    if total_delta <= 0:
        return 0.0
    busy = max(0, total_delta - idle_delta)
    return round((busy / total_delta) * 100.0, 2)


def collect_sample(run_id, phase, window_seconds=0.5):
    """Collect one timestamped real CPU and available RAM observation."""
    cpu_percent = measure_cpu_percent(window_seconds=window_seconds)
    avail_ram_gb = get_available_ram_gb()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {
        "Timestamp": timestamp,
        "Run_ID": run_id,
        "Phase": phase,
        "CPU_Load_Percent": cpu_percent,
        "Available_RAM_GB": avail_ram_gb,
    }


def write_samples(samples, output_path, append=False):
    """Write samples to CSV; refuses to overwrite an existing file unless append=True."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "Timestamp",
        "Run_ID",
        "Phase",
        "CPU_Load_Percent",
        "Available_RAM_GB",
    ]

    file_exists = output_path.exists()
    if file_exists and not append:
        raise FileExistsError(f"Refusing to overwrite existing CSV: {output_path}")

    mode = "a" if (file_exists and append) else "w"
    with output_path.open(mode, newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if not (file_exists and append):
            writer.writeheader()
        writer.writerows(samples)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record real CPU and available RAM measurements."
    )
    parser.add_argument("--run-id", default="manual-check", help="Experiment run ID")
    parser.add_argument(
        "--phase",
        default="Idle baseline",
        help="Experiment phase label (e.g. 'Idle baseline', 'Under load')",
    )
    parser.add_argument("--samples", type=int, default=1, help="Number of samples")
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Seconds between samples",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output CSV path",
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="Append to an existing CSV instead of failing if it exists",
    )
    parser.add_argument(
        "--min-ram-gb",
        type=float,
        default=None,
        help="Exit non-zero if any sample reports available RAM below this threshold",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Print measurements without writing a CSV file",
    )
    args = parser.parse_args(argv)

    if args.samples < 1:
        parser.error("--samples must be at least 1")
    if args.interval < 0:
        parser.error("--interval cannot be negative")

    rows = []
    for idx in range(args.samples):
        sample = collect_sample(args.run_id, args.phase)
        rows.append(sample)
        print(
            f"{sample['Timestamp']} | run={sample['Run_ID']} | "
            f"phase={sample['Phase']} | cpu={sample['CPU_Load_Percent']}% | "
            f"avail_ram={sample['Available_RAM_GB']} GB"
        )
        if idx + 1 < args.samples and args.interval > 0:
            time.sleep(args.interval)

    if not args.no_write:
        write_samples(rows, args.output, append=args.append)
        print(f"Saved {len(rows)} sample(s) to {args.output}")

    if args.min_ram_gb is not None:
        min_seen = min(row["Available_RAM_GB"] for row in rows)
        if min_seen < args.min_ram_gb:
            print(
                f"SAFETY BLOCK: available RAM {min_seen} GB < required {args.min_ram_gb} GB",
                file=sys.stderr,
            )
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
