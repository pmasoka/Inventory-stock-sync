
import json
import logging
import time
import sys
from collections import defaultdict
from pathlib import Path

# Add the project root to Python's import path BEFORE importing app.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import httpx

from app.core.config import settings
from app.services.stock_file_service import read_stock_file

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

PAGE_LIMIT = 100
REQUEST_INTERVAL_SECONDS = 1.1
MAX_RETRIES = 5

OUTPUT_FILE = Path("reports/wb_barcode_mapping.json")


def fetch_all_cards() -> list[dict]:
    """Retrieve all product cards using read-only cursor pagination."""

    url = f"{settings.WB_CONTENT_API}/content/v2/get/cards/list"

    headers = {
        "Authorization": settings.WB_API_TOKEN,
        "Content-Type": "application/json",
    }

    cursor = {"limit": PAGE_LIMIT}
    cards = []
    previous_cursor = None
    page_number = 0

    with httpx.Client(timeout=60) as client:
        while True:
            payload = {
                "settings": {
                    "sort": {"ascending": True},
                    "cursor": cursor,
                    "filter": {"withPhoto": -1},
                }
            }

            response = None

            for attempt in range(1, MAX_RETRIES + 1):
                response = client.post(
                    url,
                    headers=headers,
                    json=payload,
                )

                if response.status_code == 200:
                    break

                if response.status_code == 429 or response.status_code >= 500:
                    wait_seconds = min(2 ** attempt, 30)
                    logger.warning(
                        "Content API returned HTTP %s. Retry %s/%s in %s seconds.",
                        response.status_code,
                        attempt,
                        MAX_RETRIES,
                        wait_seconds,
                    )
                    time.sleep(wait_seconds)
                    continue

                raise RuntimeError(
                    f"Content API request failed: "
                    f"HTTP {response.status_code}: {response.text[:1000]}"
                )

            if response is None or response.status_code != 200:
                raise RuntimeError(
                    "Unable to retrieve product cards after maximum retries."
                )

            data = response.json()
            page_cards = data.get("cards", [])
            response_cursor = data.get("cursor", {})

            if not isinstance(page_cards, list):
                raise RuntimeError("Unexpected Content API response: cards is not a list.")

            if not isinstance(response_cursor, dict):
                raise RuntimeError("Unexpected Content API response: cursor is not an object.")

            page_number += 1
            cards.extend(page_cards)

            logger.info(
                "Page %s: received %s cards. Total retrieved: %s.",
                page_number,
                len(page_cards),
                len(cards),
            )

            page_total = response_cursor.get("total")

            if not isinstance(page_total, int):
                raise RuntimeError("Content API response is missing cursor.total.")

            if page_total < PAGE_LIMIT:
                logger.info("Last page reached.")
                break

            updated_at = response_cursor.get("updatedAt")
            nm_id = response_cursor.get("nmID")

            if updated_at is None or nm_id is None:
                raise RuntimeError("Pagination cursor is missing updatedAt or nmID.")

            next_cursor = (updated_at, nm_id)

            if next_cursor == previous_cursor:
                raise RuntimeError(
                    "Content API repeated the pagination cursor. "
                    "Stopped to prevent an incomplete or infinite export."
                )

            previous_cursor = next_cursor

            cursor = {
                "limit": PAGE_LIMIT,
                "updatedAt": updated_at,
                "nmID": nm_id,
            }

            time.sleep(REQUEST_INTERVAL_SECONDS)

    return cards


def build_mapping(cards: list[dict], csv_stocks: dict[str, int]) -> dict:
    """Match CSV barcodes to Wildberries size identifiers."""

    candidates = defaultdict(dict)

    for card in cards:
        nm_id = card.get("nmID")
        vendor_code = card.get("vendorCode")

        for size in card.get("sizes", []):
            chrt_id = size.get("chrtID")

            if chrt_id is None:
                continue

            for sku in size.get("skus", []):
                barcode = str(sku).strip()

                if barcode in csv_stocks:
                    candidates[barcode][str(chrt_id)] = {
                        "chrtID": chrt_id,
                        "nmID": nm_id,
                        "vendorCode": vendor_code,
                        "quantity": csv_stocks[barcode],
                    }

    matched = {}
    unmatched = []
    ambiguous = {}

    for barcode, quantity in csv_stocks.items():
        barcode_candidates = list(candidates.get(barcode, {}).values())

        if len(barcode_candidates) == 1:
            matched[barcode] = barcode_candidates[0]

        elif len(barcode_candidates) == 0:
            unmatched.append({
                "barcode": barcode,
                "quantity": quantity,
            })

        else:
            ambiguous[barcode] = barcode_candidates

    return {
        "warehouse_id": 514789,
        "cards_fetched": len(cards),
        "unique_card_ids": len({
            str(card.get("nmID"))
            for card in cards
            if card.get("nmID") is not None
        }),
        "csv_unique_barcodes": len(csv_stocks),
        "matched_count": len(matched),
        "unmatched_count": len(unmatched),
        "ambiguous_count": len(ambiguous),
        "matched": matched,
        "unmatched": unmatched,
        "ambiguous": ambiguous,
    }


def main():
    logger.info("Starting read-only Wildberries product mapping.")

    csv_result = read_stock_file(settings.STOCKS_FILE_PATH)

    if csv_result.status != "ok":
        raise RuntimeError(
            f"Cannot map products because CSV status is "
            f"{csv_result.status}: {csv_result.errors}"
        )

    logger.info(
        "CSV loaded: %s rows, %s unique barcodes.",
        csv_result.total_rows,
        len(csv_result.stocks),
    )

    cards = fetch_all_cards()

    report = build_mapping(cards, csv_result.stocks)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n========== PRODUCT MAPPING REPORT ==========")
    print("Warehouse ID:", report["warehouse_id"])
    print("Cards fetched:", report["cards_fetched"])
    print("Unique Wildberries cards:", report["unique_card_ids"])
    print("CSV unique barcodes:", report["csv_unique_barcodes"])
    print("Matched:", report["matched_count"])
    print("Unmatched:", report["unmatched_count"])
    print("Ambiguous:", report["ambiguous_count"])
    print("Report saved:", OUTPUT_FILE)

    print("\nFirst 10 matched products:")
    for barcode, item in list(report["matched"].items())[:10]:
        print(
            barcode,
            "-> chrtID:",
            item["chrtID"],
            "| nmID:",
            item["nmID"],
            "| quantity:",
            item["quantity"],
        )

    print("\nFirst 10 unmatched barcodes:")
    for item in report["unmatched"][:10]:
        print(item)

    print("\nFirst 10 ambiguous barcodes:")
    for barcode, items in list(report["ambiguous"].items())[:10]:
        print(barcode, "->", items)

    print("\nRead-only mapping completed. No Wildberries stock was changed.")


if __name__ == "__main__":
    main()
