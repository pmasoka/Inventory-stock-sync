
from types import SimpleNamespace

import pytest

from app import main


class StopMonitor(Exception):
    """Stop the infinite monitor after one test iteration."""


def make_result(csv_status, status="dry_run_ready"):
    return SimpleNamespace(
        status=status,
        csv_status=csv_status,
        warehouse_id=514789,
        csv_rows=0,
        csv_unique_barcodes=0,
        planned_updates=2985 if csv_status in ("missing", "empty") else 0,
        unmatched_barcodes=20,
        ambiguous_barcodes=0,
        conflicting_barcodes=0,
        errors=[],
        updates=[],
    )


async def run_monitor_once(
    monkeypatch,
    result,
    live_enabled,
    allow_zero_stock,
):
    queue_calls = []

    monkeypatch.setattr(
        main,
        "StockSyncOrchestrator",
        lambda: SimpleNamespace(
            run_dry_run=lambda: result
        ),
    )

    monkeypatch.setattr(
        main.settings,
        "WB_STOCK_SYNC_ENABLED",
        live_enabled,
    )

    monkeypatch.setattr(
        main.settings,
        "WB_ALLOW_ZERO_STOCK_ON_EMPTY_FILE",
        allow_zero_stock,
    )

    def fake_enqueue(warehouse_id, products):
        queue_calls.append({
            "warehouse_id": warehouse_id,
            "products": products,
        })

        return {
            "created": len(products),
            "updated": 0,
            "unchanged": 0,
            "total": len(products),
        }

    monkeypatch.setattr(
        main,
        "enqueue_stock_updates",
        fake_enqueue,
    )

    monkeypatch.setattr(
        main,
        "refresh_queue_monitoring",
        lambda: {},
    )

    monkeypatch.setattr(
        main,
        "stock_monitor_state",
        {},
    )

    async def stop_after_one_cycle(seconds):
        raise StopMonitor()

    monkeypatch.setattr(
        main.asyncio,
        "sleep",
        stop_after_one_cycle,
    )

    with pytest.raises(StopMonitor):
        await main.stock_file_monitor()

    return main.stock_monitor_state, queue_calls


@pytest.mark.asyncio
@pytest.mark.parametrize("csv_status", ["missing", "empty"])
async def test_zero_stock_queue_blocked_when_protection_disabled(
    monkeypatch,
    csv_status,
):
    state, queue_calls = await run_monitor_once(
        monkeypatch,
        make_result(csv_status),
        live_enabled=True,
        allow_zero_stock=False,
    )

    assert state["status"] == "zero_stock_blocked"
    assert "Zero-stock protection is disabled." in state["errors"][0]
    assert queue_calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("csv_status", ["missing", "empty"])
async def test_zero_stock_queue_allowed_when_protection_enabled(
    monkeypatch,
    csv_status,
):
    state, queue_calls = await run_monitor_once(
        monkeypatch,
        make_result(csv_status),
        live_enabled=True,
        allow_zero_stock=True,
    )

    assert state["status"] == "queue_updated"
    assert len(queue_calls) == 1
    assert queue_calls[0]["warehouse_id"] == 514789


@pytest.mark.asyncio
async def test_invalid_csv_never_enters_queue_even_when_protection_enabled(
    monkeypatch,
):
    state, queue_calls = await run_monitor_once(
        monkeypatch,
        make_result("invalid", status="invalid_file"),
        live_enabled=True,
        allow_zero_stock=True,
    )

    assert state["status"] == "invalid_file"
    assert queue_calls == []


@pytest.mark.asyncio
async def test_dry_run_never_enters_queue(
    monkeypatch,
):
    state, queue_calls = await run_monitor_once(
        monkeypatch,
        make_result("missing"),
        live_enabled=False,
        allow_zero_stock=True,
    )

    assert state["status"] == "dry_run_ready"
    assert state["mode"] == "dry_run"
    assert queue_calls == []
