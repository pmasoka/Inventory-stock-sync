import threading
import time

from app.services.rate_limiter import SharedRateLimiter

def test_shared_limiter_spaces_concurrent_request_starts():
    limiter = SharedRateLimiter()
    interval = 0.03
    start = threading.Barrier(5)
    timestamps = []
    timestamps_lock = threading.Lock()

    def make_request():
        start.wait()
        limiter.wait(interval)

        with timestamps_lock:
            timestamps.append(time.monotonic())

    threads = [
        threading.Thread(target=make_request)
        for _ in range(5)
    ]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    timestamps.sort()

    assert len(timestamps) == 5

    for previous, current in zip(
        timestamps,
        timestamps[1:],
    ):
        assert current - previous >= interval * 0.8
