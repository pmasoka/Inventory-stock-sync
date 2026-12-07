import json
import logging
import sys
import time
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings

REPORT_FILE = Path("reports/wb_barcode_mapping.json")
OUTPUT_FILE = Path("reports/unmatched_barcode_check.json")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

def main():
    report = json.loads(REPORT_FILE.read_text(encoding="utf-8"))
    unmatched = report["unmatched"]

    url = f"{settings.WB_CONTENT_API}/content/v2/get/cards/list"
    headers = {
        "Authorization": settings.WB_API_TOKEN,
        "Content-Type": "application/json",
    }

    results = []

    with httpx.Client(timeout=60) as client:
        for index, item in enumerate(unmatched, start=1):
            barcode = item["barcode"]

            payload = {
                "settings": {
                    "sort": {"ascending": True},
                    "cursor": {"limit": 100},
                    "filter": {
                        "withPhoto": -1,
                        "textSearch": barcode,
                    },
                }
            }

            try:
                response = client.post(url, headers=headers, json=payload)

                if response.status_code != 200:
                    result = {
                        "barcode": barcode,
                        "status": "api_error",
                        "http_status": response.status_code,
                        "details": response.text[:500],
                    }
                else:
                    cards = response.json().get("cards", [])
                    exact_matches = []

                    for card in cards:
                        for size in card.get("sizes", []):
                            if barcode in [str(sku).strip() for sku in size.get("skus", [])]:
                                exact_matches.append({
                                    "nmID": card.get("nmID"),
                                    "vendorCode": card.get("vendorCode"),
                                    "chrtID": size.get("chrtID"),
                                })

                    result = {
                        "barcode": barcode,
                        "status": "found" if exact_matches else "not_found",
                        "matches": exact_matches,
                        "cards_returned": len(cards),
                    }

            except httpx.RequestError as exc:
                result = {
                    "barcode": barcode,
                    "status": "request_error",
                    "details": str(exc),
                }

            results.append(result)

            logger.info(
                "[%s/%s] Barcode %s: %s",
                index,
                len(unmatched),
                barcode,
                result["status"],
            )

            if index < len(unmatched):
                time.sleep(1.1)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    found = sum(item["status"] == "found" for item in results)
    not_found = sum(item["status"] == "not_found" for item in results)
    errors = len(results) - found - not_found

    print("\n========== TARGETED BARCODE CHECK ==========")
    print("Checked:", len(results))
    print("Found:", found)
    print("Not found:", not_found)
    print("Errors:", errors)
    print("Report:", OUTPUT_FILE)

    for item in results:
        if item["status"] == "found":
            print(item["barcode"], "->", item["matches"])


if __name__ == "__main__":
    main()
