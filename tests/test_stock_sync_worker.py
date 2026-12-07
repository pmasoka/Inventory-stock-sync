
from types import SimpleNamespace

import pytest

from app.services.stock_sync_worker import StockSyncWorker


def make_item(
    item_id=1,
    chrt_id=101,
    quantity=10,
    attempts=1,
):
    return SimpleNamespace(
        id=item_id,
        warehouse_id=514789,
        chrt_id=chrt_id,
        nm_id=12345,
        vendor_code="TS-0001",
        barcode="111111",
        barcodes=("111111",),
        quantity=quantity,
        attempts=attempts,
    )


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeQueueService:
    def __init__(self, items=None, mark_status=None):
        self.items = items or []
        self.mark_status = mark_status

        self.claim_calls = []
        self.success_calls = []
        self.retry_calls = []
        self.failed_calls = []

    def claim_next(self, db, limit=1):
        self.claim_calls.append(limit)
        return self.items[:limit]

    def mark_success(self, **kwargs):
        self.success_calls.append(kwargs)
        return self.mark_status or "succeeded"

    def mark_retry(self, **kwargs):
        self.retry_calls.append(kwargs)
        return self.mark_status or "retry_wait"

    def mark_failed(self, **kwargs):
        self.failed_calls.append(kwargs)
        return self.mark_status or "failed"


class FakeStockService:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def update_and_verify(self, warehouse_id, product):
        self.calls.append({
            "warehouse_id": warehouse_id,
            "product": product,
        })

        if self.error:
            raise self.error

        return self.result


def make_result(
    status="succeeded",
    http_status=204,
    retryable=False,
    error=None,
):
    return SimpleNamespace(
        status=status,
        http_status=http_status,
        retryable=retryable,
        error=error,
        requests_sent=2,
        request_data={"update": {"method": "PUT"}},
        response_data={"update": {"status_code": 204}},
    )


def configure_worker(monkeypatch, queue, stock, sessions):
    def session_factory():
        session = FakeSession()
        sessions.append(session)
        return session

    monkeypatch.setattr(
        "app.services.stock_sync_worker.SessionLocal",
        session_factory,
    )

    return StockSyncWorker(
        queue_service=queue,
        stock_service=stock,
    )


def test_empty_queue_does_not_call_wildberries(monkeypatch):
    queue = FakeQueueService()
    stock = FakeStockService()
    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    result = worker.process_next()

    assert result is None
    assert queue.claim_calls == [1]
    assert stock.calls == []
    assert len(sessions) == 1
    assert sessions[0].closed is True


def test_successful_product_is_marked_succeeded(monkeypatch):
    queue = FakeQueueService(items=[make_item()])
    stock = FakeStockService(result=make_result())
    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    result = worker.process_next()

    assert result["status"] == "succeeded"
    assert result["result"] == "succeeded"
    assert result["requests_sent"] == 2

    assert len(stock.calls) == 1
    assert stock.calls[0]["warehouse_id"] == 514789

    product = stock.calls[0]["product"]
    assert product.chrt_id == 101
    assert product.quantity == 10

    assert len(queue.success_calls) == 1
    assert queue.success_calls[0]["item_id"] == 1
    assert queue.success_calls[0]["processed_quantity"] == 10
    assert queue.success_calls[0]["request_data"]
    assert queue.success_calls[0]["response_data"]

    assert queue.retry_calls == []
    assert queue.failed_calls == []
    assert all(session.closed for session in sessions)


def test_temporary_api_error_is_scheduled_for_retry(monkeypatch):
    queue = FakeQueueService(items=[make_item(attempts=2)])
    stock = FakeStockService(
        result=make_result(
            status="retry",
            http_status=503,
            retryable=True,
            error="Service unavailable",
        )
    )
    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    result = worker.process_next()

    assert result["status"] == "retry_wait"
    assert result["result"] == "retry"

    assert len(queue.retry_calls) == 1
    assert queue.retry_calls[0]["item_id"] == 1
    assert queue.retry_calls[0]["delay_seconds"] == 60
    assert queue.retry_calls[0]["http_status"] == 503
    assert queue.retry_calls[0]["error"] == "Service unavailable"

    assert queue.success_calls == []
    assert queue.failed_calls == []
    assert all(session.closed for session in sessions)


def test_permanent_api_error_is_marked_failed(monkeypatch):
    queue = FakeQueueService(items=[make_item()])
    stock = FakeStockService(
        result=make_result(
            status="failed",
            http_status=401,
            error="Unauthorized",
        )
    )
    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    result = worker.process_next()

    assert result["status"] == "failed"
    assert len(queue.failed_calls) == 1
    assert queue.failed_calls[0]["item_id"] == 1
    assert queue.failed_calls[0]["http_status"] == 401

    assert queue.success_calls == []
    assert queue.retry_calls == []
    assert all(session.closed for session in sessions)


def test_unexpected_service_exception_is_scheduled_for_retry(
    monkeypatch,
):
    queue = FakeQueueService(items=[make_item(attempts=3)])
    stock = FakeStockService(
        error=RuntimeError("Unexpected test error")
    )
    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    result = worker.process_next()

    assert result["status"] == "retry_wait"
    assert "Unexpected test error" in result["error"]

    assert len(queue.retry_calls) == 1
    assert queue.retry_calls[0]["delay_seconds"] == 120

    assert queue.success_calls == []
    assert queue.failed_calls == []
    assert all(session.closed for session in sessions)


def test_worker_uses_retry_delay_cap():
    worker = StockSyncWorker(
        retry_base_seconds=30,
        retry_max_seconds=900,
    )

    assert worker._retry_delay(1) == 30
    assert worker._retry_delay(2) == 60
    assert worker._retry_delay(3) == 120
    assert worker._retry_delay(10) == 900
    assert worker._retry_delay(20) == 900


def test_changed_quantity_can_remain_pending(monkeypatch):
    queue = FakeQueueService(
        items=[make_item()],
        mark_status="pending",
    )
    stock = FakeStockService(result=make_result())
    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    result = worker.process_next()

    # The real queue service returns "pending" when the desired
    # quantity changed while the old quantity was being processed.
    assert result["status"] == "pending"
    assert len(queue.success_calls) == 1


def test_product_retries_multiple_times_and_eventually_succeeds(
    monkeypatch,
):
    queue = FakeQueueService(
        items=[
            make_item(attempts=1),
            make_item(attempts=2),
            make_item(attempts=3),
            make_item(attempts=4),
        ]
    )

    def claim_next_one_at_a_time(db, limit=1):
        queue.claim_calls.append(limit)
        if not queue.items:
            return []
        return [queue.items.pop(0)]

    queue.claim_next = claim_next_one_at_a_time

    stock = FakeStockService()
    stock.results = [
        make_result(
            status="retry",
            http_status=503,
            retryable=True,
            error="Service unavailable",
        ),
        make_result(
            status="retry",
            http_status=429,
            retryable=True,
            error="Rate limit exceeded",
        ),
        make_result(
            status="retry",
            http_status=502,
            retryable=True,
            error="Bad gateway",
        ),
        make_result(
            status="succeeded",
            http_status=204,
        ),
    ]

    def update_and_verify(warehouse_id, product):
        stock.calls.append({
            "warehouse_id": warehouse_id,
            "product": product,
        })
        return stock.results.pop(0)

    stock.update_and_verify = update_and_verify

    sessions = []

    worker = configure_worker(
        monkeypatch, queue, stock, sessions
    )

    results = [
        worker.process_next(),
        worker.process_next(),
        worker.process_next(),
        worker.process_next(),
    ]

    assert [result["status"] for result in results] == [
        "retry_wait",
        "retry_wait",
        "retry_wait",
        "succeeded",
    ]

    assert [call["delay_seconds"] for call in queue.retry_calls] == [
        30,
        60,
        120,
    ]

    assert len(queue.retry_calls) == 3
    assert len(queue.success_calls) == 1
    assert queue.failed_calls == []
    assert len(stock.calls) == 4
    assert stock.results == []
    assert all(session.closed for session in sessions)
