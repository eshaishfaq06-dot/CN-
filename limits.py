
import threading
import time


# Maximum simultaneous client connections
MAX_CONNECTIONS = 2000

# Maximum requests allowed in progress
MAX_IN_FLIGHT_REQUESTS = 500

# Maximum time to wait for client data (seconds)
READ_TIMEOUT = 30

# Maximum idle time before a connection is considered inactive
IDLE_TIMEOUT = 120

# Maximum requests allowed per client per second
CLIENT_REQUEST_RATE = 10

# How often to remove inactive rate-limiter clients
RATE_LIMITER_CLEANUP_INTERVAL = 60


class ConnectionLimiter:
    """Controls the number of active client connections."""

    def __init__(self, maximum=MAX_CONNECTIONS):
        self.maximum = maximum
        self.active_connections = 0
        self.lock = threading.Lock()

    def acquire(self):
        """Reserve a connection slot."""

        with self.lock:
            if self.active_connections >= self.maximum:
                return False

            self.active_connections += 1
            return True

    def release(self):
        """Release a connection slot."""

        with self.lock:
            if self.active_connections > 0:
                self.active_connections -= 1


class RequestLimiter:
    """Controls the number of requests being processed."""

    def __init__(self, maximum=MAX_IN_FLIGHT_REQUESTS):
        self.semaphore = threading.BoundedSemaphore(maximum)

    def acquire(self):
        """Try to reserve a request-processing slot."""

        return self.semaphore.acquire(blocking=False)

    def release(self):
        """Release a request-processing slot."""

        self.semaphore.release()


class RateLimiter:
    """Limits how frequently an individual client sends requests."""

    def __init__(self, maximum=CLIENT_REQUEST_RATE):
        self.maximum = maximum
        self.clients = {}
        self.lock = threading.Lock()
        self.last_cleanup = time.monotonic()

    def allow_request(self, client_id):
        """Allow requests within a one-second window."""

        current_time = time.monotonic()

        with self.lock:
            if current_time - self.last_cleanup >= RATE_LIMITER_CLEANUP_INTERVAL:
                stale_clients = [
                    key for key, timestamps in self.clients.items()
                    if not timestamps or current_time - timestamps[-1] >= 1
                ]
                for key in stale_clients:
                    del self.clients[key]
                self.last_cleanup = current_time

            requests = self.clients.get(client_id, [])

            # Keep only requests from the last second
            requests = [
                timestamp for timestamp in requests
                if current_time - timestamp < 1
            ]

            if len(requests) >= self.maximum:
                self.clients[client_id] = requests
                return False

            requests.append(current_time)
            self.clients[client_id] = requests

            return True
