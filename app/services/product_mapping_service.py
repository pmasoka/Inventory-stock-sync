

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StockUpdate:
    barcode: str
    chrt_id: int
    nm_id: int | None
    vendor_code: str | None
    quantity: int
    barcodes: tuple[str, ...]


@dataclass
class StockMappingResult:
    warehouse_id: int
    updates: list[StockUpdate]
    unmatched: list[str]
    ambiguous: dict[str, list[dict[str, Any]]]
    conflicts: dict[int, list[str]]

    @property
    def matched_count(self) -> int:
        return len(self.updates)

    @property
    def unmatched_count(self) -> int:
        return len(self.unmatched)

    @property
    def ambiguous_count(self) -> int:
        return len(self.ambiguous)

    @property
    def conflict_count(self) -> int:
        return sum(len(barcodes) for barcodes in self.conflicts.values())


def _positive_integer(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a positive integer.")

    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{field_name} must be a positive integer."
        ) from exc

    if result <= 0 or str(result) != str(value):
        raise ValueError(f"{field_name} must be a positive integer.")

    return result


def load_mapping_report(mapping_file_path: str | Path) -> dict:
    """Load and validate the saved read-only Wildberries mapping report."""
    path = Path(mapping_file_path)

    if not path.exists():
        raise FileNotFoundError(f"Mapping report not found: {path}")

    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read mapping report: {exc}") from exc

    if not isinstance(report, dict):
        raise ValueError("Mapping report must contain a JSON object.")

    if "warehouse_id" not in report:
        raise ValueError("Mapping report is missing warehouse_id.")

    warehouse_id = _positive_integer(
        report["warehouse_id"], "warehouse_id"
    )

    matched = report.get("matched")
    ambiguous = report.get("ambiguous", {})

    if not isinstance(matched, dict):
        raise ValueError("Mapping report field 'matched' must be an object.")

    if not isinstance(ambiguous, dict):
        raise ValueError("Mapping report field 'ambiguous' must be an object.")

    return {
        "warehouse_id": warehouse_id,
        "matched": matched,
        "ambiguous": ambiguous,
    }


def build_stock_update_plan(
    csv_stocks: dict[str, int],
    mapping_file_path: str | Path = "reports/wb_barcode_mapping.json",
) -> StockMappingResult:
    """
    Build a safe stock-update plan without calling the Wildberries API.

    Multiple barcodes belonging to the same chrtID and product are
    aggregated by adding their CSV quantities.
    """
    if not isinstance(csv_stocks, dict):
        raise ValueError("csv_stocks must be a dictionary.")

    report = load_mapping_report(mapping_file_path)

    matched_mapping = report["matched"]
    ambiguous_mapping = report["ambiguous"]

    candidates: list[StockUpdate] = []
    unmatched: list[str] = []
    ambiguous: dict[str, list[dict[str, Any]]] = {}

    for barcode, quantity in csv_stocks.items():
        barcode = str(barcode).strip()

        if isinstance(quantity, bool) or not isinstance(quantity, int):
            raise ValueError(
                f"Invalid quantity for barcode {barcode}: {quantity}"
            )

        if quantity < 0:
            raise ValueError(
                f"Negative quantity for barcode {barcode}: {quantity}"
            )

        if barcode in ambiguous_mapping:
            options = ambiguous_mapping[barcode]

            if not isinstance(options, list):
                raise ValueError(
                    f"Ambiguous mapping for {barcode} must be a list."
                )

            ambiguous[barcode] = options
            continue

        mapping = matched_mapping.get(barcode)

        if mapping is None:
            unmatched.append(barcode)
            continue

        if not isinstance(mapping, dict):
            raise ValueError(
                f"Invalid mapping entry for barcode {barcode}."
            )

        chrt_id = _positive_integer(
            mapping.get("chrtID"),
            f"chrtID for barcode {barcode}",
        )

        nm_id = mapping.get("nmID")

        if nm_id is not None:
            nm_id = _positive_integer(
                nm_id,
                f"nmID for barcode {barcode}",
            )

        vendor_code = mapping.get("vendorCode")

        candidates.append(
            StockUpdate(
                barcode=barcode,
                chrt_id=chrt_id,
                nm_id=nm_id,
                vendor_code=vendor_code,
                quantity=quantity,
                barcodes=(barcode,),
            )
        )

    # Group barcodes by their Wildberries size identifier.
    chrt_id_groups: dict[int, list[StockUpdate]] = defaultdict(list)

    for candidate in candidates:
        chrt_id_groups[candidate.chrt_id].append(candidate)

    conflicts: dict[int, list[str]] = {}
    updates: list[StockUpdate] = []

    for chrt_id, group in chrt_id_groups.items():
        if len(group) == 1:
            updates.append(group[0])
            continue

        # Only aggregate when all entries belong to the same product.
        product_identities = {
            (item.nm_id, item.vendor_code)
            for item in group
        }

        if len(product_identities) != 1:
            conflicts[chrt_id] = [
                item.barcode for item in group
            ]
            continue

        source_barcodes = tuple(
            sorted(item.barcode for item in group)
        )

        combined_quantity = sum(
            item.quantity for item in group
        )

        first_item = group[0]

        updates.append(
            StockUpdate(
                barcode=source_barcodes[0],
                chrt_id=chrt_id,
                nm_id=first_item.nm_id,
                vendor_code=first_item.vendor_code,
                quantity=combined_quantity,
                barcodes=source_barcodes,
            )
        )

    updates.sort(key=lambda item: item.chrt_id)
    unmatched.sort()

    return StockMappingResult(
        warehouse_id=report["warehouse_id"],
        updates=updates,
        unmatched=unmatched,
        ambiguous=ambiguous,
        conflicts=conflicts,
    )

