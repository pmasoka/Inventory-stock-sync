
import json

from app.services.stock_sync_orchestrator import StockSyncOrchestrator


def create_mapping_file(tmp_path):
    mapping_file = tmp_path / "mapping.json"

    mapping_file.write_text(
        json.dumps(
            {
                "warehouse_id": 514789,
                "matched": {
                    "111111": {
                        "chrtID": 1001,
                        "nmID": 2001,
                        "vendorCode": "PRODUCT-1",
                    },
                    "222222": {
                        "chrtID": 1002,
                        "nmID": 2002,
                        "vendorCode": "PRODUCT-2",
                    },
                },
                "ambiguous": {},
            }
        ),
        encoding="utf-8",
    )

    return mapping_file


def test_normal_csv_prepares_stock_updates(tmp_path):
    mapping_file = create_mapping_file(tmp_path)
    stock_file = tmp_path / "stocks.csv"

    stock_file.write_text(
        "баркод;остаток\n"
        "111111;15\n"
        "222222;25\n",
        encoding="utf-8",
    )

    orchestrator = StockSyncOrchestrator(
        stock_file_path=str(stock_file),
        mapping_file_path=str(mapping_file),
    )

    result = orchestrator.run_dry_run()

    assert result.status == "dry_run_ready"
    assert result.warehouse_id == 514789
    assert result.planned_updates == 2
    assert result.requests_sent == 0

    quantities = {
        update.barcode: update.quantity
        for update in result.updates
    }

    assert quantities == {
        "111111": 15,
        "222222": 25,
    }


def test_missing_csv_prepares_zero_stock_for_all_mapped_products(
    tmp_path,
):
    mapping_file = create_mapping_file(tmp_path)

    stock_file = tmp_path / "missing.csv"

    orchestrator = StockSyncOrchestrator(
        stock_file_path=str(stock_file),
        mapping_file_path=str(mapping_file),
    )

    result = orchestrator.run_dry_run()

    assert result.status == "dry_run_ready"
    assert result.csv_status == "missing"
    assert result.planned_updates == 2
    assert result.requests_sent == 0

    assert all(
        update.quantity == 0
        for update in result.updates
    )


def test_empty_csv_prepares_zero_stock_for_all_mapped_products(
    tmp_path,
):
    mapping_file = create_mapping_file(tmp_path)
    stock_file = tmp_path / "empty.csv"

    stock_file.write_text(
        "баркод;остаток\n",
        encoding="utf-8",
    )

    orchestrator = StockSyncOrchestrator(
        stock_file_path=str(stock_file),
        mapping_file_path=str(mapping_file),
    )

    result = orchestrator.run_dry_run()

    assert result.status == "dry_run_ready"
    assert result.csv_status == "empty"
    assert result.planned_updates == 2
    assert result.requests_sent == 0

    assert all(
        update.quantity == 0
        for update in result.updates
    )


def test_invalid_csv_stops_without_preparing_updates(tmp_path):
    mapping_file = create_mapping_file(tmp_path)
    stock_file = tmp_path / "invalid.csv"

    stock_file.write_text(
        "wrong_header;another_header\n"
        "111111;15\n",
        encoding="utf-8",
    )

    orchestrator = StockSyncOrchestrator(
        stock_file_path=str(stock_file),
        mapping_file_path=str(mapping_file),
    )

    result = orchestrator.run_dry_run()

    assert result.status == "invalid_file"
    assert result.planned_updates == 0
    assert result.requests_sent == 0
    assert len(result.errors) > 0
