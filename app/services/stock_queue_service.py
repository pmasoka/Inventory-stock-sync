
import logging

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.stock_sync_item import StockSyncItem
from app.models.stock_sync_run import StockSyncRun
from app.services.product_mapping_service import StockUpdate

logger = logging.getLogger(__name__)


def utc_now():
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class QueuedStockItem:
    id: int
    warehouse_id: int
    chrt_id: int
    nm_id: int | None
    vendor_code: str | None
    barcode: str
    barcodes: tuple[str, ...]
    quantity: int
    attempts: int


class StockQueueService:
    """
    Persistent queue for individual Wildberries stock updates.

    This service manages database records and synchronization runs.
    It does not make Wildberries API requests.
    """

    def _get_or_create_active_run(
        self,
        db: Session,
        warehouse_id: int,
    ) -> StockSyncRun:
        run = db.execute(
            select(StockSyncRun)
            .where(
                StockSyncRun.warehouse_id == warehouse_id,
                StockSyncRun.status == "processing",
            )
            .order_by(StockSyncRun.started_at.desc())
            .limit(1)
            .with_for_update()
        ).scalar_one_or_none()

        if run is None:
            run = StockSyncRun(
                warehouse_id=warehouse_id,
                status="processing",
                total_products=0,
                successful_products=0,
                failed_products=0,
                started_at=utc_now(),
            )
            db.add(run)
            db.flush()

            logger.info(
                "Created stock synchronization run %s for warehouse %s",
                run.id,
                warehouse_id,
            )

        return run

    def _refresh_run(
        self,
        db: Session,
        run_id: int | None,
    ) -> None:
        if run_id is None:
            return

        run = db.get(StockSyncRun, run_id)

        if run is None:
            logger.warning(
                "Cannot refresh missing stock synchronization run %s",
                run_id,
            )
            return

        counts = db.execute(
            select(
                StockSyncItem.status,
                func.count(StockSyncItem.id),
            )
            .where(StockSyncItem.run_id == run_id)
            .group_by(StockSyncItem.status)
        ).all()

        status_counts = {
            status: count
            for status, count in counts
        }

        total = sum(status_counts.values())
        successful = status_counts.get("succeeded", 0)
        failed = status_counts.get("failed", 0)

        run.total_products = total
        run.successful_products = successful
        run.failed_products = failed

        terminal_products = successful + failed

        if total > 0 and terminal_products == total:
            run.status = "completed"

            if run.completed_at is None:
                run.completed_at = utc_now()

            logger.info(
                "Stock synchronization run %s completed: "
                "%s total, %s successful, %s failed",
                run.id,
                total,
                successful,
                failed,
            )
        else:
            run.status = "processing"
            run.completed_at = None

    def enqueue_updates(
        self,
        db: Session,
        warehouse_id: int,
        products: list[StockUpdate],
    ) -> dict:
        created = 0
        updated = 0
        unchanged = 0
        active_run = None

        try:
            for product in products:
                item = db.execute(
                    select(StockSyncItem)
                    .where(
                        StockSyncItem.warehouse_id == warehouse_id,
                        StockSyncItem.chrt_id == product.chrt_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                if item is None:
                    if active_run is None:
                        active_run = self._get_or_create_active_run(
                            db,
                            warehouse_id,
                        )

                    item = StockSyncItem(
                        warehouse_id=warehouse_id,
                        chrt_id=product.chrt_id,
                        nm_id=product.nm_id,
                        vendor_code=product.vendor_code,
                        barcode=product.barcode,
                        barcodes=list(product.barcodes),
                        quantity=product.quantity,
                        status="pending",
                        attempts=0,
                        run_id=active_run.id,
                    )

                    db.add(item)
                    created += 1
                    continue

                item_identity = (
                    item.nm_id,
                    item.vendor_code,
                )
                product_identity = (
                    product.nm_id,
                    product.vendor_code,
                )

                if item_identity != product_identity:
                    raise ValueError(
                        f"Product identity changed for chrt_id "
                        f"{product.chrt_id}. Existing identity "
                        f"{item_identity}; new identity {product_identity}."
                    )

                changed = (
                    item.quantity != product.quantity
                    or item.barcode != product.barcode
                    or item.barcodes != list(product.barcodes)
                )

                if not changed:
                    unchanged += 1
                    continue

                if active_run is None:
                    active_run = self._get_or_create_active_run(
                        db,
                        warehouse_id,
                    )

                item.barcode = product.barcode
                item.barcodes = list(product.barcodes)
                item.quantity = product.quantity
                item.status = "pending"
                item.attempts = 0
                item.next_retry_at = None
                item.last_http_status = None
                item.last_error = None
                item.last_request = None
                item.last_response = None
                item.last_attempt_at = None
                item.succeeded_at = None
                item.run_id = active_run.id

                updated += 1

            if active_run is not None:
                db.flush()
                self._refresh_run(db, active_run.id)

            db.commit()

        except Exception:
            db.rollback()
            logger.exception("Could not enqueue stock updates")
            raise

        result = {
            "created": created,
            "updated": updated,
            "unchanged": unchanged,
            "total": len(products),
            "run_id": active_run.id if active_run is not None else None,
        }

        logger.info("Stock queue updated: %s", result)
        return result

    def claim_next(
        self,
        db: Session,
        limit: int = 1,
    ) -> list[QueuedStockItem]:
        """
        Claim pending or due-for-retry products.

        FOR UPDATE SKIP LOCKED prevents two workers from claiming
        the same database record simultaneously.
        """
        if limit < 1:
            raise ValueError("limit must be at least 1")

        now = utc_now()
        stale_before = now - timedelta(minutes=5)

        eligible = or_(
            StockSyncItem.status == "pending",
            (
                (StockSyncItem.status == "retry_wait")
                & (
                    (StockSyncItem.next_retry_at.is_(None))
                    | (StockSyncItem.next_retry_at <= now)
                )
            ),
            (
                (StockSyncItem.status == "processing")
                & (StockSyncItem.last_attempt_at < stale_before)
            ),
        )

        try:
            records = db.execute(
                select(StockSyncItem)
                .where(eligible)
                .order_by(
                    StockSyncItem.next_retry_at.asc().nullsfirst(),
                    StockSyncItem.id.asc(),
                )
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).scalars().all()

            claimed = []

            for item in records:
                item.status = "processing"
                item.attempts += 1
                item.last_attempt_at = now
                item.next_retry_at = None

                claimed.append(
                    QueuedStockItem(
                        id=item.id,
                        warehouse_id=item.warehouse_id,
                        chrt_id=item.chrt_id,
                        nm_id=item.nm_id,
                        vendor_code=item.vendor_code,
                        barcode=item.barcode,
                        barcodes=tuple(item.barcodes or []),
                        quantity=item.quantity,
                        attempts=item.attempts,
                    )
                )

            db.commit()
            return claimed

        except Exception:
            db.rollback()
            logger.exception("Could not claim stock queue items")
            raise

    def mark_success(
        self,
        db: Session,
        item_id: int,
        processed_quantity: int,
        http_status: int,
        request_data: dict,
        response_data: dict,
    ) -> str:
        item = db.get(StockSyncItem, item_id)

        if item is None:
            raise ValueError(f"Queue item {item_id} not found")

        item.last_http_status = http_status
        item.last_request = request_data
        item.last_response = response_data
        item.last_error = None

        if item.quantity != processed_quantity:
            item.status = "pending"
            item.next_retry_at = None
            item.succeeded_at = None
            result = "pending"
        else:
            item.status = "succeeded"
            item.next_retry_at = None
            item.succeeded_at = utc_now()
            result = "succeeded"

        db.flush()
        self._refresh_run(db, item.run_id)

        db.commit()
        return result

    def mark_retry(
        self,
        db: Session,
        item_id: int,
        processed_quantity: int,
        error: str,
        http_status: int | None = None,
        request_data: dict | None = None,
        response_data: dict | None = None,
        delay_seconds: int = 30,
    ) -> str:
        item = db.get(StockSyncItem, item_id)

        if item is None:
            raise ValueError(f"Queue item {item_id} not found")

        item.last_http_status = http_status
        item.last_error = error
        item.last_request = request_data
        item.last_response = response_data

        if item.quantity != processed_quantity:
            item.status = "pending"
            item.next_retry_at = None
            result = "pending"
        else:
            item.status = "retry_wait"
            item.next_retry_at = (
                utc_now() + timedelta(seconds=max(1, delay_seconds))
            )
            result = "retry_wait"

        db.flush()
        self._refresh_run(db, item.run_id)

        db.commit()
        return result

    def mark_failed(
        self,
        db: Session,
        item_id: int,
        processed_quantity: int,
        error: str,
        http_status: int | None = None,
        request_data: dict | None = None,
        response_data: dict | None = None,
    ) -> str:
        item = db.get(StockSyncItem, item_id)

        if item is None:
            raise ValueError(f"Queue item {item_id} not found")

        item.last_http_status = http_status
        item.last_error = error
        item.last_request = request_data
        item.last_response = response_data

        if item.quantity != processed_quantity:
            item.status = "pending"
            item.next_retry_at = None
            result = "pending"
        else:
            item.status = "failed"
            item.next_retry_at = None
            result = "failed"

        db.flush()
        self._refresh_run(db, item.run_id)

        db.commit()
        return result
