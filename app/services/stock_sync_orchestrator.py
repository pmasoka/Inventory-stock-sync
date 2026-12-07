
import logging
from dataclasses import asdict, dataclass
from typing import Any

from app.core.config import settings
from app.services.product_mapping_service import (
    StockMappingResult,
    build_stock_update_plan,
    load_mapping_report,
)
from app.services.stock_file_service import read_stock_file
from app.services.wildberries_stock_service import StockUpdate

logger = logging.getLogger(__name__)


@dataclass
class StockSyncRun:
    status: str
    mode: str
    warehouse_id: int | None
    csv_status: str
    csv_rows: int
    csv_unique_barcodes: int
    planned_updates: int
    unmatched_barcodes: int
    ambiguous_barcodes: int
    conflicting_barcodes: int
    successful_updates: int
    failed_products: int
    requests_sent: int
    errors: list[str]
    updates: list[StockUpdate]


class StockSyncOrchestrator:
    """
    Prepare stock synchronization runs.

    This version is intentionally dry-run only.
    It does not call the Wildberries API.
    """

    def __init__(
        self,
        stock_file_path: str | None = None,
        mapping_file_path: str = "reports/wb_barcode_mapping.json",
    ):
        self.stock_file_path = (
            stock_file_path or settings.STOCKS_FILE_PATH
        )
        self.mapping_file_path = mapping_file_path

    def _zero_stock_plan(self) -> StockMappingResult:
        """
        Prepare zero quantities for every barcode in the saved
        matched mapping report.
        """
        report = load_mapping_report(self.mapping_file_path)

        zero_stocks = {
            barcode: 0
            for barcode in report["matched"]
        }

        return build_stock_update_plan(
            zero_stocks,
            self.mapping_file_path,
        )

    def run_dry_run(self) -> StockSyncRun:
        """
        Read the CSV and prepare a stock update plan.

        No HTTP requests are made by this method.
        """
        logger.info("Starting stock synchronization dry run")

        file_result = read_stock_file(self.stock_file_path)

        if file_result.status == "invalid":
            logger.error(
                "Stock synchronization stopped: invalid CSV: %s",
                file_result.errors,
            )

            return StockSyncRun(
                status="invalid_file",
                mode="dry_run",
                warehouse_id=None,
                csv_status=file_result.status,
                csv_rows=file_result.total_rows,
                csv_unique_barcodes=0,
                planned_updates=0,
                unmatched_barcodes=0,
                ambiguous_barcodes=0,
                conflicting_barcodes=0,
                successful_updates=0,
                failed_products=0,
                requests_sent=0,
                errors=file_result.errors,
                updates=[],
            )

        try:
            if file_result.status in ("missing", "empty"):
                logger.warning(
                    "CSV status is '%s'. Preparing zero stock for "
                    "all mapped products.",
                    file_result.status,
                )
                mapping_result = self._zero_stock_plan()
            elif file_result.status == "ok":
                mapping_result = build_stock_update_plan(
                    file_result.stocks,
                    self.mapping_file_path,
                )
            else:
                raise ValueError(
                    f"Unexpected CSV status: {file_result.status}"
                )

        except (OSError, ValueError, TypeError) as exc:
            logger.exception("Could not prepare stock update plan")

            return StockSyncRun(
                status="planning_error",
                mode="dry_run",
                warehouse_id=None,
                csv_status=file_result.status,
                csv_rows=file_result.total_rows,
                csv_unique_barcodes=len(file_result.stocks),
                planned_updates=0,
                unmatched_barcodes=0,
                ambiguous_barcodes=0,
                conflicting_barcodes=0,
                successful_updates=0,
                failed_products=0,
                requests_sent=0,
                errors=[str(exc)],
                updates=[],
            )

        result = StockSyncRun(
            status="dry_run_ready",
            mode="dry_run",
            warehouse_id=mapping_result.warehouse_id,
            csv_status=file_result.status,
            csv_rows=file_result.total_rows,
            csv_unique_barcodes=len(file_result.stocks),
            planned_updates=mapping_result.matched_count,
            unmatched_barcodes=mapping_result.unmatched_count,
            ambiguous_barcodes=mapping_result.ambiguous_count,
            conflicting_barcodes=mapping_result.conflict_count,
            successful_updates=0,
            failed_products=0,
            requests_sent=0,
            errors=[],
            updates=mapping_result.updates,
        )

        logger.info(
            "Dry run prepared: warehouse=%s, updates=%s, "
            "unmatched=%s, ambiguous=%s, conflicts=%s",
            result.warehouse_id,
            result.planned_updates,
            result.unmatched_barcodes,
            result.ambiguous_barcodes,
            result.conflicting_barcodes,
        )

        return result

    @staticmethod
    def to_dict(result: StockSyncRun) -> dict[str, Any]:
        """Convert the run result into JSON-compatible data."""
        data = asdict(result)
        data["updates"] = [
            asdict(update) for update in result.updates
        ]
        return data
