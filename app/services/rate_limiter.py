import threading
import time

class SharedRateLimiter:
    """Reserve request start times safely across worker threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._next_request_at = 0.0

    def wait(self, min_interval: float) -> None:
        interval = max(0.0, float(min_interval))

        with self._lock:
            now = time.monotonic()
            scheduled_at = max(now, self._next_request_at)
            self._next_request_at = scheduled_at + interval
            delay = scheduled_at - now

        if delay > 0:
            time.sleep(delay)

# Shared by every WildberriesStockService instance in this process.
wildberries_rate_limiter = SharedRateLimiter()
