
import json
import logging

from app.services.stock_sync_orchestrator import StockSyncOrchestrator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

orchestrator = StockSyncOrchestrator()

result = orchestrator.run_dry_run()

print("\n========== STOCK SYNC DRY RUN ==========")
print(json.dumps(
    {
        key: value
        for key, value in orchestrator.to_dict(result).items()
        if key != "updates"
    },
    indent=4,
    ensure_ascii=False,
))

print("\nFirst 5 planned updates:")
for update in result.updates[:5]:
    print(
        f"Barcode(s): {', '.join(update.barcodes)} | "
        f"chrtID: {update.chrt_id} | "
        f"Quantity: {update.quantity}"
    )

print("\n=========================================")
print("DRY RUN ONLY - NO WILDBERRIES API UPDATES SENT")
