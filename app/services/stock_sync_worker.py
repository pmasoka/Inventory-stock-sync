
import logging

from app.db.session import SessionLocal
from app.services.product_mapping_service import StockUpdate
from app.services.stock_queue_service import StockQueueService
from app.services.wildberries_stock_service import WildberriesStockService

logger = logging.getLogger(__name__)


class StockSyncWorker:
    """
    Processes individual products from the persistent stock queue.

    One claimed queue item produces one PUT request and one
    verification POST request.
    """

    def __init__(
        self,
        queue_service=None,
        stock_service=None,
        retry_base_seconds: int = 30,
        retry_max_seconds: int = 900,
    ):
        self.queue_service = queue_service or StockQueueService()

        # Keep one service instance so rate limiting is preserved
        # between products.
        self.stock_service = stock_service or WildberriesStockService()

        self.retry_base_seconds = max(1, retry_base_seconds)
        self.retry_max_seconds = max(
            self.retry_base_seconds,
            retry_max_seconds,
        )

    def _retry_delay(self, attempts: int) -> int:
        exponent = min(max(attempts - 1, 0), 10)

        delay = self.retry_base_seconds * (2 ** exponent)

        return min(delay, self.retry_max_seconds)

    def process_next(self) -> dict | None:
        """
        Claim and process one product.

        Returns None when no product is ready.
        """

        claim_db = SessionLocal()

        try:
            claimed_items = self.queue_service.claim_next(
                claim_db,
                limit=1,
            )
        finally:
            claim_db.close()

        if not claimed_items:
            return None

        item = claimed_items[0]

        product = StockUpdate(
            barcode=item.barcode,
            chrt_id=item.chrt_id,
            nm_id=item.nm_id,
            vendor_code=item.vendor_code,
            quantity=item.quantity,
            barcodes=item.barcodes,
        )

        logger.info(
            "Processing stock queue item: id=%s chrt_id=%s "
            "quantity=%s attempt=%s",
            item.id,
            item.chrt_id,
            item.quantity,
            item.attempts,
        )

        try:
            result = self.stock_service.update_and_verify(
                warehouse_id=item.warehouse_id,
                product=product,
            )

        except Exception as exc:
            logger.exception(
                "Unexpected error processing stock queue item %s",
                item.id,
            )

            db = SessionLocal()

            try:
                delay = self._retry_delay(item.attempts)

                queue_status = self.queue_service.mark_retry(
                    db=db,
                    item_id=item.id,
                    processed_quantity=item.quantity,
                    error=f"Unexpected worker error: {exc}",
                    delay_seconds=delay,
                )
            finally:
                db.close()

            return {
                "item_id": item.id,
                "chrt_id": item.chrt_id,
                "status": queue_status,
                "error": str(exc),
            }

        db = SessionLocal()

        try:
            if result.status == "succeeded":
                queue_status = self.queue_service.mark_success(
                    db=db,
                    item_id=item.id,
                    processed_quantity=item.quantity,
                    http_status=result.http_status or 200,
                    request_data=result.request_data or {},
                    response_data=result.response_data or {},
                )

            elif result.status == "retry":
                delay = self._retry_delay(item.attempts)

                queue_status = self.queue_service.mark_retry(
                    db=db,
                    item_id=item.id,
                    processed_quantity=item.quantity,
                    error=result.error or "Temporary Wildberries API error",
                    http_status=result.http_status,
                    request_data=result.request_data,
                    response_data=result.response_data,
                    delay_seconds=delay,
                )

            else:
                queue_status = self.queue_service.mark_failed(
                    db=db,
                    item_id=item.id,
                    processed_quantity=item.quantity,
                    error=result.error or "Permanent Wildberries API error",
                    http_status=result.http_status,
                    request_data=result.request_data,
                    response_data=result.response_data,
                )

        finally:
            db.close()

        logger.info(
            "Stock queue item processed: id=%s chrt_id=%s "
            "result=%s queue_status=%s requests=%s",
            item.id,
            item.chrt_id,
            result.status,
            queue_status,
            result.requests_sent,
        )

        return {
            "item_id": item.id,
            "chrt_id": item.chrt_id,
            "quantity": item.quantity,
            "result": result.status,
            "status": queue_status,
            "http_status": result.http_status,
            "requests_sent": result.requests_sent,
            "error": result.error,
        }
