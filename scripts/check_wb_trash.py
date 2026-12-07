import json
import logging
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import httpx

from app.core.config import settings

INPUT_FILE = Path("reports/wb_barcode_mapping.json")
OUTPUT_FILE = Path("reports/wb_trash_check.json")

PAGE_LIMIT = 100
REQUEST_INTERVAL = 1.1

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)


def fetch_trash_cards():
    url = f"{settings.WB_CONTENT_API}/content/v2/get/cards/trash"

    headers = {
        "Authorization": settings.WB_API_TOKEN,
        "Content-Type": "application/json",
    }

    cursor = {"limit": PAGE_LIMIT}
    cards = []
    previous_cursor = None

    with httpx.Client(timeout=60) as client:
        while True:
            payload = {
                "settings": {
                    "sort": {"ascending": True},
                    "cursor": cursor,
                }
            }

            response = client.post(
                url,
                headers=headers,
                json=payload,
            )

            if response.status_code != 200:
                raise RuntimeError(
                    f"Trash API failed: HTTP {response.status_code}: "
                    f"{response.text[:1000]}"
                )

            data = response.json()
            page_cards = data.get("cards", [])
            response_cursor = data.get("cursor", {})

            if not isinstance(page_cards, list):
                raise RuntimeError("Unexpected trash response: cards is not a list.")

            cards.extend(page_cards)

            logger.info(
                "Retrieved %s trash cards. Total: %s",
                len(page_cards),
                len(cards),
            )

            total = response_cursor.get("total")

            if not isinstance(total, int):
                raise RuntimeError("Trash response is missing cursor.total.")

            if total < PAGE_LIMIT:
                break

            trashed_at = response_cursor.get("trashedAt")
            nm_id = response_cursor.get("nmID")

            if trashed_at is None or nm_id is None:
                raise RuntimeError("Trash pagination cursor is incomplete.")

            next_cursor = (trashed_at, nm_id)

            if next_cursor == previous_cursor:
                raise RuntimeError("Repeated trash pagination cursor.")

            previous_cursor = next_cursor

            cursor = {
                "limit": PAGE_LIMIT,
                "trashedAt": trashed_at,
                "nmID": nm_id,
            }

            time.sleep(REQUEST_INTERVAL)

    return cards


def main():
    report = json.loads(INPUT_FILE.read_text(encoding="utf-8"))
    unmatched = {
        item["barcode"]: item["quantity"]
        for item in report["unmatched"]
    }

    logger.info("Checking %s unmatched barcodes against trash.", len(unmatched))

    cards = fetch_trash_cards()
    matches = {}

    for card in cards:
        for size in card.get("sizes", []):
            chrt_id = size.get("chrtID")

            for sku in size.get("skus", []):
                barcode = str(sku).strip()

                if barcode in unmatched:
                    matches.setdefault(barcode, []).append({
                        "chrtID": chrt_id,
                        "nmID": card.get("nmID"),
                        "vendorCode": card.get("vendorCode"),
                        "quantity": unmatched[barcode],
                        "trashedAt": card.get("trashedAt"),
                    })

    results = {
        "trash_cards_fetched": len(cards),
        "unmatched_barcodes_checked": len(unmatched),
        "found_in_trash": len(matches),
        "not_found_in_trash": len(unmatched) - len(matches),
        "matches": matches,
        "not_found": [
            barcode for barcode in unmatched if barcode not in matches
        ],
    }

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n========== TRASH CHECK REPORT ==========")
    print("Trash cards fetched:", results["trash_cards_fetched"])
    print("Barcodes checked:", results["unmatched_barcodes_checked"])
    print("Found in trash:", results["found_in_trash"])
    print("Not found in trash:", results["not_found_in_trash"])

    for barcode, items in matches.items():
        print("\nFOUND:", barcode)
        for item in items:
            print(item)

    print("\nReport saved:", OUTPUT_FILE)
    print("Read-only check completed. No cards or stocks were changed.")


if __name__ == "__main__":
    main()
