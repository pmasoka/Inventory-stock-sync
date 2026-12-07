
import csv
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

logger = logging.getLogger(__name__)

EXPECTED_COLUMNS = {"баркод", "остаток"}


@dataclass
class StockFileResult:
    status: str
    stocks: dict[str, int]
    total_rows: int
    errors: list[str]


def parse_quantity(value: str) -> int:
    value = value.strip()

    if not value or value.lower() == "н/д":
        return 0

    try:
        quantity = Decimal(value.replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid stock quantity: {value}") from exc

    if not quantity.is_finite():
        raise ValueError(f"Invalid stock quantity: {value}")

    if quantity < 0:
        return 0

    return int(quantity)


def read_stock_file(
    file_path: str | Path = "exchange/stocks.csv",
) -> StockFileResult:
    path = Path(file_path)

    if not path.exists():
        return StockFileResult("missing", {}, 0, [])

    if not path.is_file():
        return StockFileResult(
            "invalid", {}, 0, [f"Stock path is not a file: {path}"]
        )

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file, delimiter=";")

            if reader.fieldnames is None:
                return StockFileResult("empty", {}, 0, [])

            reader.fieldnames = [name.strip() for name in reader.fieldnames]

            if set(reader.fieldnames) != EXPECTED_COLUMNS:
                return StockFileResult(
                    "invalid", {}, 0,
                    [f"Unexpected CSV columns: {reader.fieldnames}"],
                )

            stocks: dict[str, int] = {}
            errors: list[str] = []
            total_rows = 0

            for row_number, row in enumerate(reader, start=2):
                if not row or all(
                    value is None or not str(value).strip()
                    for value in row.values()
                ):
                    continue

                total_rows += 1
                barcode = (row.get("баркод") or "").strip()
                raw_quantity = (row.get("остаток") or "").strip()

                if not barcode or not barcode.isdigit():
                    errors.append(
                        f"Row {row_number}: invalid barcode '{barcode}'"
                    )
                    continue

                try:
                    quantity = parse_quantity(raw_quantity)
                except ValueError as exc:
                    errors.append(
                        f"Row {row_number}, barcode {barcode}: {exc}"
                    )
                    continue

                stocks[barcode] = stocks.get(barcode, 0) + quantity

    except (OSError, UnicodeError, csv.Error) as exc:
        logger.exception("Could not read stock file")
        return StockFileResult("invalid", {}, 0, [str(exc)])

    if total_rows == 0:
        return StockFileResult("empty", {}, 0, [])

    if errors:
        return StockFileResult("invalid", {}, total_rows, errors)

    logger.info(
        "Stock file successfully read: %s rows, %s unique products",
        total_rows,
        len(stocks),
    )

    return StockFileResult("ok", stocks, total_rows, [])
