import pytest

from app.services.stock_file_service import (
    parse_quantity,
    read_stock_file,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", 0),
        ("   ", 0),
        ("н/д", 0),
        ("Н/Д", 0),
        ("-3", 0),
        ("-1", 0),
        ("12,5", 12),
        ("12.5", 12),
        ("12,9", 12),
        ("15", 15),
        ("0", 0),
    ],
)
def test_parse_quantity(value, expected):
    assert parse_quantity(value) == expected


def test_duplicate_barcodes_are_added(tmp_path):
    csv_file = tmp_path / "stocks.csv"
    csv_file.write_text(
        "баркод;остаток\n"
        "123456;100\n"
        "123456;200\n"
        "654321;50\n",
        encoding="utf-8",
    )

    result = read_stock_file(csv_file)

    assert result.status == "ok"
    assert result.stocks == {
        "123456": 300,
        "654321": 50,
    }


def test_blank_and_unavailable_values_become_zero(tmp_path):
    csv_file = tmp_path / "stocks.csv"
    csv_file.write_text(
        "баркод;остаток\n"
        "111111;\n"
        "222222;н/д\n"
        "333333;-3\n",
        encoding="utf-8",
    )

    result = read_stock_file(csv_file)

    assert result.status == "ok"
    assert result.stocks == {
        "111111": 0,
        "222222": 0,
        "333333": 0,
    }


def test_missing_file(tmp_path):
    result = read_stock_file(tmp_path / "missing.csv")

    assert result.status == "missing"
    assert result.stocks == {}


def test_header_only_file_is_empty(tmp_path):
    csv_file = tmp_path / "stocks.csv"
    csv_file.write_text(
        "баркод;остаток\n",
        encoding="utf-8",
    )

    result = read_stock_file(csv_file)

    assert result.status == "empty"
    assert result.stocks == {}


def test_invalid_quantity_rejects_entire_file(tmp_path):
    csv_file = tmp_path / "stocks.csv"
    csv_file.write_text(
        "баркод;остаток\n"
        "111111;10\n"
        "222222;invalid\n",
        encoding="utf-8",
    )

    result = read_stock_file(csv_file)

    assert result.status == "invalid"
    assert result.stocks == {}
    assert result.errors
