
import json
import logging

from dataclasses import asdict, dataclass
from typing import Any

import httpx

from app.core.config import settings
from app.services.product_mapping_service import StockUpdate
from app.services.rate_limiter import wildberries_rate_limiter

logger = logging.getLogger(__name__)


@dataclass
class ProductSyncResult:
    barcode: str
    barcodes: tuple[str, ...]
    chrt_id: int
    nm_id: int | None
    vendor_code: str | None
    quantity: int
    status: str
    http_status: int | None = None
    error: str | None = None
    retryable: bool = False
    requests_sent: int = 0
    request_data: dict[str, Any] | None = None
    response_data: dict[str, Any] | None = None


class WildberriesStockService:
    """
    Individual Wildberries stock update service.

    Each update contains exactly one product.

    Retry scheduling is handled by the persistent PostgreSQL queue,
    not by this service.
    """

    RETRYABLE_STATUSES = {
        408,
        425,
        429,
        500,
        502,
        503,
        504,
        406,
    }

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        min_request_interval: float | None = None,
        timeout: float = 30.0,
    ):
        self.base_url = (
            base_url or settings.WB_MARKETPLACE_API
        ).rstrip("/")

        self.token = (
            settings.WB_API_TOKEN if token is None else token
        )

        configured_interval = (
            settings.WB_MIN_REQUEST_INTERVAL_SECONDS
            if min_request_interval is None
            else min_request_interval
        )

        self.min_request_interval = max(
            0.0, configured_interval
        )
        self.timeout = timeout
        self.rate_limiter = wildberries_rate_limiter

    @staticmethod
    def _safe_headers(headers: Any) -> dict[str, str]:
        sensitive_headers = {
            "authorization",
            "cookie",
            "set-cookie",
        }

        return {
            key: (
                "[REDACTED]"
                if key.lower() in sensitive_headers
                else value
            )
            for key, value in headers.items()
        }

    @staticmethod
    def _response_details(
        response: httpx.Response,
    ) -> dict[str, Any]:
        return {
            "status_code": response.status_code,
            "headers": WildberriesStockService._safe_headers(
                response.headers
            ),
            "body": response.text,
            "request_id": (
                response.headers.get("X-Request-ID")
                or response.headers.get("X-Request-Id")
            ),
        }

    def _wait_for_rate_limit(self) -> None:
        self.rate_limiter.wait(self.min_request_interval)

    def _send_request(
        self,
        client: httpx.Client,
        method: str,
        url: str,
        payload: dict[str, Any],
    ) -> httpx.Response:
        self._wait_for_rate_limit()

        logger.info(
            "WB API request: method=%s url=%s payload=%s",
            method,
            url,
            json.dumps(payload, ensure_ascii=False),
        )

        response = client.request(
            method,
            url,
            json=payload,
            timeout=self.timeout,
        )

        logger.info(
            "WB API response: %s",
            json.dumps(
                self._response_details(response),
                ensure_ascii=False,
            ),
        )

        return response

    def _failure_result(
        self,
        product: StockUpdate,
        error: str,
        http_status: int | None,
        requests_sent: int,
        request_data: dict[str, Any] | None,
        response_data: dict[str, Any] | None,
        retryable: bool,
    ) -> ProductSyncResult:
        result = ProductSyncResult(
            barcode=product.barcode,
            barcodes=product.barcodes,
            chrt_id=product.chrt_id,
            nm_id=product.nm_id,
            vendor_code=product.vendor_code,
            quantity=product.quantity,
            status="retry" if retryable else "failed",
            http_status=http_status,
            error=error,
            retryable=retryable,
            requests_sent=requests_sent,
            request_data=request_data,
            response_data=response_data,
        )

        logger.error(
            "WB product update unsuccessful: %s",
            json.dumps(asdict(result), ensure_ascii=False),
        )

        return result

    def _process_product(
        self,
        client: httpx.Client,
        warehouse_id: int,
        product: StockUpdate,
    ) -> ProductSyncResult:

        if warehouse_id <= 0:
            raise ValueError("Invalid warehouse ID")

        if product.chrt_id <= 0:
            raise ValueError("Invalid chrtID")

        if product.quantity < 0:
            raise ValueError("Stock quantity cannot be negative")

        update_url = (
            f"{self.base_url}/api/v3/stocks/{warehouse_id}"
        )

        update_payload = {
            "stocks": [
                {
                    "chrtId": product.chrt_id,
                    "amount": product.quantity,
                }
            ]
        }

        update_request = {
            "method": "PUT",
            "url": update_url,
            "payload": update_payload,
        }

        requests_sent = 0

        try:
            update_response = self._send_request(
                client,
                "PUT",
                update_url,
                update_payload,
            )
            requests_sent += 1

        except httpx.RequestError as exc:
            return self._failure_result(
                product,
                str(exc),
                None,
                requests_sent + 1,
                update_request,
                None,
                True,
            )

        update_details = self._response_details(update_response)

        if not 200 <= update_response.status_code < 300:
            status = update_response.status_code

            return self._failure_result(
                product,
                (
                    f"Stock PUT failed: HTTP {status}: "
                    f"{update_response.text}"
                ),
                status,
                requests_sent,
                update_request,
                update_details,
                status in self.RETRYABLE_STATUSES,
            )

        # The PUT was accepted. Now verify the actual stock.
        verify_payload = {
            "chrtIds": [product.chrt_id]
        }

        verify_url = update_url

        verify_request = {
            "method": "POST",
            "url": verify_url,
            "payload": verify_payload,
        }

        try:
            verify_response = self._send_request(
                client,
                "POST",
                verify_url,
                verify_payload,
            )
            requests_sent += 1

        except httpx.RequestError as exc:
            return self._failure_result(
                product,
                f"Stock verification request failed: {exc}",
                None,
                requests_sent + 1,
                verify_request,
                update_details,
                True,
            )

        verify_details = self._response_details(verify_response)

        if verify_response.status_code != 200:
            status = verify_response.status_code

            return self._failure_result(
                product,
                (
                    f"Stock verification failed: HTTP {status}: "
                    f"{verify_response.text}"
                ),
                status,
                requests_sent,
                verify_request,
                {
                    "update": update_details,
                    "verification": verify_details,
                },
                status in self.RETRYABLE_STATUSES,
            )

        try:
            verification_body = verify_response.json()
            stocks = verification_body.get("stocks", [])

            actual_stock = next(
                (
                    item
                    for item in stocks
                    if int(item.get("chrtId", 0))
                    == product.chrt_id
                ),
                None,
            )

        except (ValueError, TypeError, AttributeError) as exc:
            return self._failure_result(
                product,
                f"Invalid stock verification response: {exc}",
                200,
                requests_sent,
                verify_request,
                verify_details,
                True,
            )

        if actual_stock is None:
            return self._failure_result(
                product,
                (
                    f"chrtID {product.chrt_id} was not "
                    "returned by the stock verification API"
                ),
                200,
                requests_sent,
                verify_request,
                verify_details,
                True,
            )

        actual_quantity = actual_stock.get("amount")

        try:
            actual_quantity = int(actual_quantity)
        except (ValueError, TypeError):
            return self._failure_result(
                product,
                "Verification returned an invalid stock quantity",
                200,
                requests_sent,
                verify_request,
                verify_details,
                True,
            )

        if actual_quantity != product.quantity:
            return self._failure_result(
                product,
                (
                    f"Stock mismatch for chrtID {product.chrt_id}: "
                    f"expected {product.quantity}, "
                    f"received {actual_quantity}"
                ),
                200,
                requests_sent,
                verify_request,
                {
                    "update": update_details,
                    "verification": verify_details,
                },
                True,
            )

        result = ProductSyncResult(
            barcode=product.barcode,
            barcodes=product.barcodes,
            chrt_id=product.chrt_id,
            nm_id=product.nm_id,
            vendor_code=product.vendor_code,
            quantity=product.quantity,
            status="succeeded",
            http_status=update_response.status_code,
            retryable=False,
            requests_sent=requests_sent,
            request_data={
                "update": update_request,
                "verification": verify_request,
            },
            response_data={
                "update": update_details,
                "verification": verify_details,
            },
        )

        logger.info(
            "WB product verified successfully: %s",
            json.dumps(asdict(result), ensure_ascii=False),
        )

        return result

    def update_and_verify(
        self,
        warehouse_id: int,
        product: StockUpdate,
        client: httpx.Client | None = None,
    ) -> ProductSyncResult:

        if not self.token:
            raise ValueError("WB_API_TOKEN is not configured.")

        headers = {
            "Authorization": self.token,
            "Content-Type": "application/json",
        }

        if client is not None:
            return self._process_product(
                client,
                warehouse_id,
                product,
            )

        with httpx.Client(
            headers=headers,
            timeout=self.timeout,
        ) as api_client:
            return self._process_product(
                api_client,
                warehouse_id,
                product,
            )
