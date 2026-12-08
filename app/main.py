
import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.core.config import settings
from app.api.v1.auth import router as auth_router
from app.db.session import SessionLocal
from app.models.stock_sync_item import StockSyncItem
from app.models.stock_sync_run import StockSyncRun
from app.services.stock_queue_service import StockQueueService
from app.services.stock_sync_orchestrator import StockSyncOrchestrator
from app.services.stock_sync_worker import StockSyncWorker


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


stock_monitor_state = {
    "status": "waiting",
    "mode": "dry_run",
    "checked_at": None,
    "last_run_completed_at": None,
    "last_dry_run_completed_at": None,
    "last_sync_completed_at": None,
    "warehouse_id": None,
    "csv_status": None,
    "total_rows": 0,
    "unique_products": 0,
    "planned_updates": 0,
    "unmatched_barcodes": 0,
    "ambiguous_barcodes": 0,
    "conflicting_barcodes": 0,
    "queue_created": 0,
    "queue_updated": 0,
    "queue_unchanged": 0,
    "pending_products": 0,
    "processing_products": 0,
    "retry_wait_products": 0,
    "successful_updates": None,
    "failed_products": None,
    "requests_sent": 0,
    "errors": [],
}

def utc_timestamp():
    return datetime.now(timezone.utc).isoformat()


def get_queue_counts():
    """Return persistent queue counts grouped by status."""
    db = SessionLocal()

    try:
        rows = db.execute(
            select(
                StockSyncItem.status,
                func.count(StockSyncItem.id),
            ).group_by(StockSyncItem.status)
        ).all()

        counts = {
            "pending": 0,
            "processing": 0,
            "retry_wait": 0,
            "succeeded": 0,
            "failed": 0,
        }

        for status, count in rows:
            counts[status] = count

        return counts

    finally:
        db.close()


def refresh_queue_monitoring():
    """Refresh dashboard values from the persistent database queue."""
    counts = get_queue_counts()

    stock_monitor_state.update({
        "pending_products": counts["pending"],
        "processing_products": counts["processing"],
        "retry_wait_products": counts["retry_wait"],
        "successful_updates": counts["succeeded"],
        "failed_products": counts["failed"],
    })

    return counts

def get_latest_sync_run():
    """Return monitoring information for the most recent synchronization run."""
    db = SessionLocal()

    try:
        run = db.execute(
            select(StockSyncRun)
            .order_by(
                StockSyncRun.started_at.desc(),
                StockSyncRun.id.desc(),
            )
            .limit(1)
        ).scalar_one_or_none()

        if run is None:
            return None

        return {
            "id": run.id,
            "warehouse_id": run.warehouse_id,
            "status": run.status,
            "total_products": run.total_products,
            "successful_products": run.successful_products,
            "failed_products": run.failed_products,
            "started_at": (
                run.started_at.isoformat()
                if run.started_at else None
            ),
            "completed_at": (
                run.completed_at.isoformat()
                if run.completed_at else None
            ),
        }

    finally:
        db.close()


def get_failed_product_details(limit=100):
    """Return recent failed products without exposing raw API requests."""
    db = SessionLocal()

    try:
        items = db.execute(
            select(StockSyncItem)
            .where(StockSyncItem.status == "failed")
            .order_by(
                StockSyncItem.updated_at.desc(),
                StockSyncItem.id.desc(),
            )
            .limit(limit)
        ).scalars().all()

        return [
            {
                "id": item.id,
                "warehouse_id": item.warehouse_id,
                "chrt_id": item.chrt_id,
                "nm_id": item.nm_id,
                "vendor_code": item.vendor_code,
                "barcode": item.barcode,
                "barcodes": item.barcodes or [],
                "quantity": item.quantity,
                "attempts": item.attempts,
                "last_http_status": item.last_http_status,
                "last_error": item.last_error,
                "last_attempt_at": (
                    item.last_attempt_at.isoformat()
                    if item.last_attempt_at else None
                ),
                "updated_at": (
                    item.updated_at.isoformat()
                    if item.updated_at else None
                ),
            }
            for item in items
        ]

    finally:
        db.close()


def enqueue_stock_updates(warehouse_id, products):
    """Add the prepared stock plan to the persistent queue."""
    db = SessionLocal()

    try:
        queue_service = StockQueueService()

        return queue_service.enqueue_updates(
            db=db,
            warehouse_id=warehouse_id,
            products=products,
        )

    finally:
        db.close()


async def stock_file_monitor():
    """
    Check the CSV periodically.

    When live synchronization is disabled, this function only
    prepares and reports a dry run.

    When explicitly enabled, it adds valid plans to the database
    queue. The separate worker processes queued products.
    """
    orchestrator = StockSyncOrchestrator()

    while True:
        try:
            result = await asyncio.to_thread(
                orchestrator.run_dry_run
            )

            completed_at = utc_timestamp()
            live_enabled = settings.WB_STOCK_SYNC_ENABLED

            stock_monitor_state.update({
                "status": result.status,
                "mode": "live_queue" if live_enabled else "dry_run",
                "checked_at": completed_at,
                "last_run_completed_at": completed_at,
                "last_dry_run_completed_at": completed_at,
                "warehouse_id": result.warehouse_id,
                "csv_status": result.csv_status,
                "total_rows": result.csv_rows,
                "unique_products": result.csv_unique_barcodes,
                "planned_updates": result.planned_updates,
                "unmatched_barcodes": result.unmatched_barcodes,
                "ambiguous_barcodes": result.ambiguous_barcodes,
                "conflicting_barcodes": result.conflicting_barcodes,
                "errors": list(result.errors),
            })

            if result.status != "dry_run_ready":
                logger.warning(
                    "Stock planning finished with status: %s",
                    result.status,
                )

            elif not live_enabled:
                logger.info(
                    "Dry run completed. No queue updates or API "
                    "requests will be made. Planned products: %s",
                    result.planned_updates,
                )

            elif (
                result.csv_status in ("missing", "empty")
                and not settings.WB_ALLOW_ZERO_STOCK_ON_EMPTY_FILE
            ):
                message = (
                    "Stock queue update blocked: CSV is missing or empty. "
                    "Zero-stock protection is disabled."
                )

                stock_monitor_state.update({
                    "status": "zero_stock_blocked",
                    "errors": [*result.errors, message],
                })

                logger.warning(message)

            elif result.csv_status == "invalid":
                logger.error(
                    "Stock queue update blocked because the CSV is invalid."
                )

            elif result.csv_status == "ok" or (
                result.csv_status in ("missing", "empty")
                and settings.WB_ALLOW_ZERO_STOCK_ON_EMPTY_FILE
            ):
                queue_result = await asyncio.to_thread(
                    enqueue_stock_updates,
                    result.warehouse_id,
                    result.updates,
                )

                stock_monitor_state.update({
                    "status": "queue_updated",
                    "queue_created": queue_result["created"],
                    "queue_updated": queue_result["updated"],
                    "queue_unchanged": queue_result["unchanged"],
                })

                refresh_queue_monitoring()

                logger.info(
                    "Stock queue prepared: created=%s updated=%s "
                    "unchanged=%s total=%s",
                    queue_result["created"],
                    queue_result["updated"],
                    queue_result["unchanged"],
                    queue_result["total"],
                )

            else:
                logger.warning(
                    "Stock queue update skipped for CSV status: %s",
                    result.csv_status,
                )

        except Exception:
            logger.exception(
                "Unexpected error during stock file monitoring"
            )

            stock_monitor_state.update({
                "status": "error",
                "checked_at": utc_timestamp(),
                "mode": (
                    "live_queue"
                    if settings.WB_STOCK_SYNC_ENABLED
                    else "dry_run"
                ),
                "errors": [
                    "Unexpected error during stock monitoring. "
                    "Check backend logs."
                ],
            })

        await asyncio.sleep(
            max(1, settings.STOCKS_POLL_INTERVAL_SECONDS)
        )

        try:
            result = await asyncio.to_thread(
                worker.process_next
            )

            if result is None:
                await asyncio.sleep(
                    max(0.1, settings.STOCK_QUEUE_POLL_INTERVAL_SECONDS)
                )
                continue

            requests_sent = result.get("requests_sent", 0) or 0

            stock_monitor_state["requests_sent"] += requests_sent

            if result.get("error"):
                logger.warning(
                    "Stock worker item %s: %s",
                    result.get("item_id"),
                    result["error"],
                )

            refresh_queue_monitoring()

        except Exception:
            logger.exception(
                "Unexpected error in stock queue worker loop"
            )

            await asyncio.sleep(
                max(1, settings.STOCK_QUEUE_POLL_INTERVAL_SECONDS)
            )
async def stock_queue_worker(worker_number: int = 1):
    """
    Process individual products from the persistent queue.

    Each worker has its own StockSyncWorker instance.
    All instances share the process-wide Wildberries rate limiter.
    """

    worker = StockSyncWorker()

    logger.info(
        "Stock queue worker %s started",
        worker_number,
    )

    while True:
        try:
            result = await asyncio.to_thread(
                worker.process_next
            )

            if result is None:
                await asyncio.sleep(
                    max(
                        0.1,
                        settings.STOCK_QUEUE_POLL_INTERVAL_SECONDS,
                    )
                )
                continue

            requests_sent = result.get("requests_sent", 0) or 0

            stock_monitor_state["requests_sent"] += requests_sent

            if result.get("error"):
                logger.warning(
                    "Stock worker %s item %s: %s",
                    worker_number,
                    result.get("item_id"),
                    result["error"],
                )

            refresh_queue_monitoring()

        except Exception:
            logger.exception(
                "Unexpected error in stock queue worker %s",
                worker_number,
            )

            await asyncio.sleep(
                max(
                    1,
                    settings.STOCK_QUEUE_POLL_INTERVAL_SECONDS,
                )
            )

@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks = []

    if settings.WB_STOCK_SYNC_ENABLED and not settings.WB_API_TOKEN:
        raise RuntimeError(
            "Live stock synchronization is enabled, "
            "but WB_API_TOKEN is not configured."
        )

    monitor_task = asyncio.create_task(stock_file_monitor())
    tasks.append(monitor_task)

    logger.info(
        "Stock file monitoring started. Interval: %s seconds",
        settings.STOCKS_POLL_INTERVAL_SECONDS,
    )

    if settings.WB_STOCK_SYNC_ENABLED:
        concurrency = max(
            1,
            int(settings.STOCK_SYNC_CONCURRENCY),
        )

        for worker_number in range(1, concurrency + 1):
            worker_task = asyncio.create_task(
                stock_queue_worker(worker_number)
            )
            tasks.append(worker_task)

        logger.warning(
            "LIVE STOCK SYNCHRONIZATION IS ENABLED. "
            "Started %s queue workers. "
            "Request interval: %s seconds. "
            "Use only one Uvicorn worker process.",
            concurrency,
            settings.WB_MIN_REQUEST_INTERVAL_SECONDS,
        )
    else:
        logger.info(
            "Live synchronization is disabled. "
            "Only dry-run monitoring is active."
        )

    try:
        yield

    finally:
        for task in tasks:
            task.cancel()

        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task

        logger.info("Stock monitoring and worker tasks stopped")


app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth_router, prefix="/api/v1")


@app.get("/")
def root():
    return {
        "message": "Wildberries Stock Synchronization API",
        "mode": (
            "live_queue"
            if settings.WB_STOCK_SYNC_ENABLED
            else "dry_run"
        ),
        "live_synchronization_enabled": settings.WB_STOCK_SYNC_ENABLED,
    }

@app.get("/health")
def health_check():
    return {"status": "healthy"}

@app.get("/api/v1/stock/status")
def get_stock_status():
    try:
        refresh_queue_monitoring()
    except Exception:
        logger.exception(
            "Could not refresh stock queue monitoring counts"
        )

    try:
        latest_run = get_latest_sync_run()
    except Exception:
        logger.exception(
            "Could not retrieve the latest synchronization run"
        )
        latest_run = None

    try:
        failed_product_details = get_failed_product_details(limit=100)
    except Exception:
        logger.exception("Could not retrieve failed product details")
        failed_product_details = []

    last_sync_completed_at = (
        latest_run["completed_at"]
        if latest_run else None
    )

    return {
        **stock_monitor_state,
        "live_synchronization_enabled": settings.WB_STOCK_SYNC_ENABLED,
        "zero_stock_protection_enabled": settings.WB_ALLOW_ZERO_STOCK_ON_EMPTY_FILE,
        "stocks_poll_interval_seconds": settings.STOCKS_POLL_INTERVAL_SECONDS,
        "last_sync_completed_at": last_sync_completed_at,
        "latest_sync_run": latest_run,
        "sync_run_id": latest_run["id"] if latest_run else None,
        "sync_run_status": latest_run["status"] if latest_run else None,
        "sync_run_started_at": (
            latest_run["started_at"] if latest_run else None
        ),
        "sync_run_completed_at": (
            latest_run["completed_at"] if latest_run else None
        ),
        "sync_run_total_products": (
            latest_run["total_products"] if latest_run else 0
        ),
        "sync_run_successful_products": (
            latest_run["successful_products"] if latest_run else 0
        ),
        "sync_run_failed_products": (
            latest_run["failed_products"] if latest_run else 0
        ),
        "failed_product_details": failed_product_details,
        "errors": list(stock_monitor_state["errors"]),
    }
