
import json

import pytest

from app.services.product_mapping_service import (
    build_stock_update_plan,
    load_mapping_report,
)


@pytest.fixture
def mapping_file(tmp_path):
    """Create a temporary mapping report for tests."""

    report = {
        "warehouse_id": 514789,
        "matched": {
            "1111111111111": {
                "chrtID": 1001,
                "nmID": 2001,
                "vendorCode": "PRODUCT-A",
                "quantity": 999,
            },
            "2222222222222": {
                "chrtID": 1002,
                "nmID": 2002,
                "vendorCode": "PRODUCT-B",
                "quantity": 888,
            },
            "3333333333333": {
                "chrtID": 1003,
                "nmID": 2003,
                "vendorCode": "PRODUCT-C",
                "quantity": 777,
            },
        },
        "unmatched": [
            {"barcode": "4444444444444", "quantity": 50}
        ],
        "ambiguous": {
            "5555555555555": [
                {"chrtID": 1005, "nmID": 2005},
                {"chrtID": 1006, "nmID": 2006},
            ]
        },
    }

    path = tmp_path / "mapping.json"
    path.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    return path


def test_load_mapping_report(mapping_file):
    report = load_mapping_report(mapping_file)

    assert report["warehouse_id"] == 514789
    assert "1111111111111" in report["matched"]


def test_builds_updates_for_matched_barcodes(mapping_file):
    csv_stocks = {
        "1111111111111": 25,
        "2222222222222": 40,
    }

    result = build_stock_update_plan(csv_stocks, mapping_file)

    assert result.warehouse_id == 514789
    assert result.matched_count == 2

    assert result.updates[0].barcode == "1111111111111"
    assert result.updates[0].chrt_id == 1001
    assert result.updates[0].quantity == 25


def test_uses_current_csv_quantity_not_saved_quantity(mapping_file):
    csv_stocks = {"1111111111111": 15}

    result = build_stock_update_plan(csv_stocks, mapping_file)

    assert result.updates[0].quantity == 15
    assert result.updates[0].quantity != 999


def test_skips_unmatched_barcodes(mapping_file):
    csv_stocks = {
        "1111111111111": 25,
        "9999999999999": 80,
    }

    result = build_stock_update_plan(csv_stocks, mapping_file)

    assert result.matched_count == 1
    assert result.unmatched == ["9999999999999"]


def test_skips_ambiguous_barcodes(mapping_file):
    csv_stocks = {
        "5555555555555": 50,
        "1111111111111": 25,
    }

    result = build_stock_update_plan(csv_stocks, mapping_file)

    assert result.matched_count == 1
    assert result.ambiguous_count == 1
    assert "5555555555555" in result.ambiguous

    report = json.loads(mapping_file.read_text(encoding="utf-8"))

    report["matched"]["2222222222222"]["chrtID"] = 1001

    mapping_file.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    csv_stocks = {
        "1111111111111": 25,
        "2222222222222": 40,
    }

    result = build_stock_update_plan(csv_stocks, mapping_file)

    assert result.matched_count == 0
    assert result.conflict_count == 2
    assert result.conflicts == {
        1001: ["1111111111111", "2222222222222"]
    }
def test_aggregates_quantities_for_same_product_and_chrt_id(tmp_path):
    mapping_file = tmp_path / "mapping.json"

    mapping_file.write_text(
        json.dumps({
            "warehouse_id": 514789,
            "matched": {
                "111111": {
                    "chrtID": 123,
                    "nmID": 456,
                    "vendorCode": "TS-0001",
                },
                "222222": {
                    "chrtID": 123,
                    "nmID": 456,
                    "vendorCode": "TS-0001",
                },
            },
            "ambiguous": {},
        }),
        encoding="utf-8",
    )

    result = build_stock_update_plan(
        {"111111": 196, "222222": 114},
        mapping_file,
    )

    assert result.matched_count == 1
    assert result.conflict_count == 0
    assert result.updates[0].chrt_id == 123
    assert result.updates[0].quantity == 310
    assert result.updates[0].barcodes == ("111111", "222222")

def test_skips_same_chrt_id_with_different_products(tmp_path):
    mapping_file = tmp_path / "mapping.json"

    mapping_file.write_text(
        json.dumps({
            "warehouse_id": 514789,
            "matched": {
                "111111": {
                    "chrtID": 123,
                    "nmID": 456,
                    "vendorCode": "TS-0001",
                },
                "222222": {
                    "chrtID": 123,
                    "nmID": 789,
                    "vendorCode": "TS-0002",
                },
            },
            "ambiguous": {},
        }),
        encoding="utf-8",
    )

    result = build_stock_update_plan(
        {"111111": 196, "222222": 114},
        mapping_file,
    )

    assert result.matched_count == 0
    assert result.conflict_count == 2
    assert result.conflicts[123] == ["111111", "222222"]

def test_rejects_negative_quantity(mapping_file):
    with pytest.raises(ValueError, match="Negative quantity"):
        build_stock_update_plan(
            {"1111111111111": -5},
            mapping_file,
        )


def test_rejects_invalid_chrt_id(mapping_file):
    report = json.loads(mapping_file.read_text(encoding="utf-8"))
    report["matched"]["1111111111111"]["chrtID"] = 0

    mapping_file.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="chrtID"):
        build_stock_update_plan(
            {"1111111111111": 25},
            mapping_file,
        )


def test_rejects_missing_mapping_report(tmp_path):
    missing_file = tmp_path / "missing.json"

    with pytest.raises(FileNotFoundError):
        load_mapping_report(missing_file)


def test_rejects_invalid_json(tmp_path):
    invalid_file = tmp_path / "invalid.json"
    invalid_file.write_text("{invalid json", encoding="utf-8")

    with pytest.raises(ValueError, match="Could not read"):
        load_mapping_report(invalid_file)
