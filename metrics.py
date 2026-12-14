
import math
import threading
import time
from bisect import bisect_left
from contextlib import contextmanager


LATENCY_BUCKET_UPPER_BOUNDS_SECONDS = tuple(
    0.001 * (2 ** index) for index in range(16)
)


class ServerMetrics:
    """
    Thread-safe server monitoring.

    Tracks connections, requests, errors,
    queue size, and request processing time.
    """

    def __init__(self):
        self.lock = threading.Lock()

        # Connection statistics
        self.total_connections = 0
        self.active_connections = 0
        self.rejected_connections = 0

        # Request statistics
        self.total_requests = 0
        self.successful_requests = 0
        self.failed_requests = 0
        self.total_errors = 0

        # Queue statistics
        self.queue_length = 0
        self.maximum_queue_length = 0

        # Request timing statistics
        self.total_latency = 0.0
        self.maximum_latency = 0.0
        self.latency_count = 0
        self._latency_buckets = [0] * (
            len(LATENCY_BUCKET_UPPER_BOUNDS_SECONDS) + 1
        )

    def connection_opened(self):
        """Record a newly accepted connection."""

        with self.lock:
            self.total_connections += 1
            self.active_connections += 1

    def connection_closed(self):
        """Record a disconnected client."""

        with self.lock:
            if self.active_connections > 0:
                self.active_connections -= 1

    def connection_rejected(self):
        """Record a rejected connection."""

        with self.lock:
            self.rejected_connections += 1

    def request_started(self):
        """Record a new request."""

        with self.lock:
            self.total_requests += 1

    def request_completed(self, latency, success=True):
        """
        Record request completion and processing time.

        latency is measured in seconds.
        """

        with self.lock:
            if success:
                self.successful_requests += 1
            else:
                self.failed_requests += 1

            self.total_latency += latency
            self.latency_count += 1

            self.maximum_latency = max(
                self.maximum_latency, latency
            )
            bucket = bisect_left(
                LATENCY_BUCKET_UPPER_BOUNDS_SECONDS, latency
            )
            self._latency_buckets[bucket] += 1

    def record_error(self):
        """Record a server error."""

        with self.lock:
            self.total_errors += 1

    def set_queue_length(self, length):
        """Update the current request queue length."""

        with self.lock:
            self.queue_length = max(0, length)

            self.maximum_queue_length = max(
                self.maximum_queue_length,
                self.queue_length
            )

    @contextmanager
    def measure_request(self):
        """
        Measure request processing time automatically.

        Example:
            with METRICS.measure_request():
                process_request()
        """

        start_time = time.perf_counter()
        success = False

        self.request_started()

        try:
            yield
            success = True

        except Exception:
            self.record_error()
            raise

        finally:
            latency = time.perf_counter() - start_time
            self.request_completed(latency, success)

    def snapshot(self):
        """Return a safe copy; percentiles are approximate bucket upper bounds."""

        with self.lock:

            average_latency = (
                self.total_latency / self.latency_count
                if self.latency_count > 0
                else 0.0
            )
            p95_latency = self._percentile_latency(0.95)
            p99_latency = self._percentile_latency(0.99)

            return {
                "total_connections": self.total_connections,
                "active_connections": self.active_connections,
                "rejected_connections": self.rejected_connections,
                "total_requests": self.total_requests,
                "successful_requests": self.successful_requests,
                "failed_requests": self.failed_requests,
                "total_errors": self.total_errors,
                "queue_length": self.queue_length,
                "maximum_queue_length": self.maximum_queue_length,
                "average_latency_seconds": round(average_latency, 6),
                "maximum_latency_seconds": round(
                    self.maximum_latency, 6
                ),
                "p95_latency_seconds": (
                    round(p95_latency, 6)
                    if p95_latency is not None
                    else None
                ),
                "p99_latency_seconds": (
                    round(p99_latency, 6)
                    if p99_latency is not None
                    else None
                )
            }

    def _percentile_latency(self, percentile):
        """Return the bucket upper bound, or None when the rank is overflowed."""

        if self.latency_count == 0:
            return 0.0

        rank = math.ceil(percentile * self.latency_count)
        cumulative_count = 0
        for upper_bound, bucket_count in zip(
            LATENCY_BUCKET_UPPER_BOUNDS_SECONDS,
            self._latency_buckets
        ):
            cumulative_count += bucket_count
            if cumulative_count >= rank:
                return upper_bound

        return None

    def display(self):
        """Print current server statistics."""

        print("\n========== SERVER METRICS ==========")

        for name, value in self.snapshot().items():
            print(f"{name}: {value}")

        print("====================================")


# Shared metrics object used by the server
METRICS = ServerMetrics()


if __name__ == "__main__":
    # Small demonstration
    METRICS.connection_opened()
    METRICS.request_started()
    METRICS.request_completed(0.025, success=True)
    METRICS.connection_closed()

    METRICS.display()
