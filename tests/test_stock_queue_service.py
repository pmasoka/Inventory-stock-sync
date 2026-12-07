
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.stock_sync_item import StockSyncItem
from app.models.stock_sync_run import StockSyncRun
from app.services.product_mapping_service import StockUpdate
from app.services.stock_queue_service import StockQueueService, utc_now


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    session = TestingSessionLocal()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def queue():
    return StockQueueService()


def make_update(
    barcode="1234567890123",
    chrt_id=1001,
    quantity=15,
    nm_id=2001,
    vendor_code="TEST-PRODUCT",
    barcodes=None,
):
    return StockUpdate(
        barcode=barcode,
        chrt_id=chrt_id,
        nm_id=nm_id,
        vendor_code=vendor_code,
        quantity=quantity,
        barcodes=tuple(barcodes or [barcode]),
    )


def get_item(db, warehouse_id=514789, chrt_id=1001):
    return db.execute(
        select(StockSyncItem).where(
            StockSyncItem.warehouse_id == warehouse_id,
            StockSyncItem.chrt_id == chrt_id,
        )
    ).scalar_one_or_none()


def test_enqueue_creates_pending_item(db, queue):
    result = queue.enqueue_updates(
        db,
        514789,
        [make_update()],
    )

    item = get_item(db)

    assert result["created"] == 1
    assert result["updated"] == 0
    assert result["unchanged"] == 0
    assert item is not None
    assert item.quantity == 15
    assert item.status == "pending"
    assert item.attempts == 0


def test_unchanged_update_does_not_create_duplicate_work(db, queue):
    queue.enqueue_updates(db, 514789, [make_update()])

    result = queue.enqueue_updates(
        db,
        514789,
        [make_update()],
    )

    assert result["created"] == 0
    assert result["updated"] == 0
    assert result["unchanged"] == 1

    items = db.execute(select(StockSyncItem)).scalars().all()
    assert len(items) == 1


def test_changed_quantity_requeues_item(db, queue):
    queue.enqueue_updates(db, 514789, [make_update()])

    item = get_item(db)
    item.status = "succeeded"
    item.succeeded_at = utc_now()
    db.commit()

    result = queue.enqueue_updates(
        db,
        514789,
        [make_update(quantity=25)],
    )

    item = get_item(db)

    assert result["updated"] == 1
    assert item.quantity == 25
    assert item.status == "pending"
    assert item.succeeded_at is None
    assert item.attempts == 0


def test_claim_next_marks_item_processing(db, queue):
    queue.enqueue_updates(db, 514789, [make_update()])

    claimed = queue.claim_next(db)

    item = get_item(db)

    assert len(claimed) == 1
    assert claimed[0].chrt_id == 1001
    assert claimed[0].quantity == 15
    assert claimed[0].attempts == 1
    assert item.status == "processing"
    assert item.attempts == 1


def test_mark_success_marks_item_succeeded(db, queue):
    queue.enqueue_updates(db, 514789, [make_update()])
    claimed = queue.claim_next(db)

    result = queue.mark_success(
        db,
        claimed[0].id,
        processed_quantity=15,
        http_status=204,
        request_data={"stocks": [{"chrtId": 1001, "amount": 15}]},
        response_data={"status_code": 204},
    )

    item = get_item(db)

    assert result == "succeeded"
    assert item.status == "succeeded"
    assert item.last_http_status == 204
    assert item.succeeded_at is not None
    assert item.last_request["stocks"][0]["amount"] == 15


def test_temporary_failure_waits_then_becomes_claimable(db, queue):
    queue.enqueue_updates(db, 514789, [make_update()])
    claimed = queue.claim_next(db)

    result = queue.mark_retry(
        db,
        claimed[0].id,
        processed_quantity=15,
        error="Temporary server error",
        http_status=503,
        delay_seconds=30,
    )

    item = get_item(db)

    assert result == "retry_wait"
    assert item.status == "retry_wait"
    assert item.next_retry_at is not None

    # Move the retry time into the past for this test.
    item.next_retry_at = utc_now() - timedelta(seconds=1)
    db.commit()

    retry_claim = queue.claim_next(db)

    assert len(retry_claim) == 1
    assert retry_claim[0].id == item.id
    assert retry_claim[0].attempts == 2


def test_changed_quantity_during_processing_is_not_marked_success(db, queue):
    queue.enqueue_updates(db, 514789, [make_update(quantity=15)])
    claimed = queue.claim_next(db)

    # Simulate the CSV being refreshed while the old quantity is in flight.
    item = get_item(db)
    item.quantity = 20
    db.commit()

    result = queue.mark_success(
        db,
        claimed[0].id,
        processed_quantity=15,
        http_status=204,
        request_data={"stocks": [{"chrtId": 1001, "amount": 15}]},
        response_data={"status_code": 204},
    )

    item = get_item(db)

    assert result == "pending"
    assert item.quantity == 20
    assert item.status == "pending"
    assert item.succeeded_at is None


def test_inconsistent_product_identity_is_rejected(db, queue):
    queue.enqueue_updates(db, 514789, [make_update()])

    with pytest.raises(ValueError, match="Product identity changed"):
        queue.enqueue_updates(
            db,
            514789,
            [
                make_update(
                    nm_id=9999,
                    vendor_code="DIFFERENT-PRODUCT",
                )
            ],
        )

    item = get_item(db)
    assert item.nm_id == 2001
    assert item.vendor_code == "TEST-PRODUCT"
    assert item.quantity == 15


def get_run(db, run_id):
    return db.get(StockSyncRun, run_id)


def test_enqueue_creates_synchronization_run(db, queue):
    result = queue.enqueue_updates(
        db,
        514789,
        [make_update()],
    )

    item = get_item(db)
    run = get_run(db, result["run_id"])

    assert result["run_id"] is not None
    assert item.run_id == run.id
    assert run.warehouse_id == 514789
    assert run.status == "processing"
    assert run.total_products == 1
    assert run.successful_products == 0
    assert run.failed_products == 0
    assert run.completed_at is None


def test_run_stays_processing_while_product_waits_for_retry(db, queue):
    queue_result = queue.enqueue_updates(
        db,
        514789,
        [make_update()],
    )

    claimed = queue.claim_next(db)

    queue.mark_retry(
        db,
        claimed[0].id,
        processed_quantity=15,
        error="Temporary server error",
        http_status=503,
        delay_seconds=30,
    )

    run = get_run(db, queue_result["run_id"])

    assert run.status == "processing"
    assert run.total_products == 1
    assert run.successful_products == 0
    assert run.failed_products == 0
    assert run.completed_at is None


def test_run_completes_after_all_products_reach_terminal_status(db, queue):
    updates = [
        make_update(chrt_id=1001, barcode="1111111111111"),
        make_update(
            chrt_id=1002,
            barcode="2222222222222",
            quantity=20,
        ),
    ]

    queue_result = queue.enqueue_updates(db, 514789, updates)
    run_id = queue_result["run_id"]

    claimed = queue.claim_next(db, limit=2)

    assert len(claimed) == 2

    queue.mark_success(
        db,
        claimed[0].id,
        processed_quantity=claimed[0].quantity,
        http_status=204,
        request_data={},
        response_data={},
    )

    run = get_run(db, run_id)

    assert run.status == "processing"
    assert run.successful_products == 1
    assert run.failed_products == 0
    assert run.completed_at is None

    queue.mark_failed(
        db,
        claimed[1].id,
        processed_quantity=claimed[1].quantity,
        error="Permanent API error",
        http_status=400,
        request_data={},
        response_data={},
    )

    run = get_run(db, run_id)

    assert run.status == "completed"
    assert run.total_products == 2
    assert run.successful_products == 1
    assert run.failed_products == 1
    assert run.completed_at is not None


def test_changed_product_gets_new_run_after_previous_run_completed(db, queue):
    first_result = queue.enqueue_updates(
        db,
        514789,
        [make_update(quantity=15)],
    )

    first_run_id = first_result["run_id"]
    claimed = queue.claim_next(db)

    queue.mark_success(
        db,
        claimed[0].id,
        processed_quantity=15,
        http_status=204,
        request_data={},
        response_data={},
    )

    first_run = get_run(db, first_run_id)

    assert first_run.status == "completed"
    assert first_run.successful_products == 1

    second_result = queue.enqueue_updates(
        db,
        514789,
        [make_update(quantity=25)],
    )

    item = get_item(db)
    second_run = get_run(db, second_result["run_id"])

    assert second_result["updated"] == 1
    assert second_result["run_id"] != first_run_id
    assert item.quantity == 25
    assert item.status == "pending"
    assert item.run_id == second_run.id
    assert second_run.status == "processing"
    assert second_run.total_products == 1


def test_previous_run_counts_remain_unchanged_after_new_run(db, queue):
    first_result = queue.enqueue_updates(
        db,
        514789,
        [make_update(quantity=15)],
    )

    first_run_id = first_result["run_id"]
    claimed = queue.claim_next(db)

    queue.mark_success(
        db,
        claimed[0].id,
        processed_quantity=15,
        http_status=204,
        request_data={},
        response_data={},
    )

    first_run = get_run(db, first_run_id)

    original_completed_at = first_run.completed_at
    original_total = first_run.total_products
    original_successful = first_run.successful_products
    original_failed = first_run.failed_products

    second_result = queue.enqueue_updates(
        db,
        514789,
        [make_update(quantity=30)],
    )

    db.refresh(first_run)

    assert second_result["run_id"] != first_run_id
    assert first_run.status == "completed"
    assert first_run.completed_at == original_completed_at
    assert first_run.total_products == original_total
    assert first_run.successful_products == original_successful
    assert first_run.failed_products == original_failed

