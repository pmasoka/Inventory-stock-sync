
from types import SimpleNamespace

import app.main as main


class FakeScalars:
    def __init__(self, items):
        self.items = items

    def all(self):
        return self.items


class FakeResult:
    def __init__(self, items):
        self.items = items

    def scalars(self):
        return FakeScalars(self.items)


class FakeDB:
    def __init__(self, items):
        self.items = items
        self.closed = False
        self.statement = None

    def execute(self, statement):
        self.statement = statement
        return FakeResult(self.items)

    def close(self):
        self.closed = True


def make_failed_item(item_id=10):
    return SimpleNamespace(
        id=item_id,
        warehouse_id=514789,
        chrt_id=987654,
        nm_id=12345,
        vendor_code="TEST-PRODUCT",
        barcode="123456789",
        barcodes=["123456789"],
        quantity=25,
        attempts=3,
        last_http_status=400,
        last_error="Invalid stock request",
        last_attempt_at=None,
        updated_at=None,
        last_request={"secret": "hidden"},
        last_response={"secret": "hidden"},
    )


def test_failed_product_details_returns_product_information(monkeypatch):
    db = FakeDB([make_failed_item()])
    monkeypatch.setattr(main, "SessionLocal", lambda: db)

    details = main.get_failed_product_details(limit=100)

    assert len(details) == 1

    product = details[0]
    assert product["id"] == 10
    assert product["warehouse_id"] == 514789
    assert product["chrt_id"] == 987654
    assert product["nm_id"] == 12345
    assert product["vendor_code"] == "TEST-PRODUCT"
    assert product["barcode"] == "123456789"
    assert product["barcodes"] == ["123456789"]
    assert product["quantity"] == 25
    assert product["attempts"] == 3
    assert product["last_http_status"] == 400
    assert product["last_error"] == "Invalid stock request"

    assert "last_request" not in product
    assert "last_response" not in product
    assert db.closed is True


def test_failed_product_details_respects_limit(monkeypatch):
    db = FakeDB([
        make_failed_item(20),
        make_failed_item(10),
    ])
    monkeypatch.setattr(main, "SessionLocal", lambda: db)

    details = main.get_failed_product_details(limit=2)

    assert len(details) == 2
    assert details[0]["id"] == 20
    assert details[1]["id"] == 10

    statement = str(db.statement).upper()
    assert "LIMIT" in statement
    assert "DESC" in statement


def test_stock_status_returns_zero_failed_products(monkeypatch):
    monkeypatch.setattr(
        main,
        "refresh_queue_monitoring",
        lambda: main.stock_monitor_state.update({
            "pending_products": 0,
            "processing_products": 0,
            "retry_wait_products": 0,
            "successful_updates": 0,
            "failed_products": 0,
        }),
    )
    monkeypatch.setattr(main, "get_latest_sync_run", lambda: None)
    monkeypatch.setattr(main, "get_failed_product_details", lambda limit: [])

    response = main.get_stock_status()

    assert response["failed_products"] == 0
    assert response["failed_product_details"] == []
    assert response["sync_run_total_products"] == 0
    assert response["sync_run_failed_products"] == 0


def test_stock_status_returns_failed_product_details(monkeypatch):
    failed_products = [{
        "id": 10,
        "barcode": "123456789",
        "chrt_id": 987654,
        "nm_id": 12345,
        "vendor_code": "TEST-PRODUCT",
        "quantity": 25,
        "attempts": 3,
        "last_http_status": 400,
        "last_error": "Invalid stock request",
    }]

    monkeypatch.setattr(
        main,
        "refresh_queue_monitoring",
        lambda: main.stock_monitor_state.update({
            "failed_products": 1,
            "successful_updates": 5,
        }),
    )
    monkeypatch.setattr(main, "get_latest_sync_run", lambda: None)
    monkeypatch.setattr(
        main,
        "get_failed_product_details",
        lambda limit: failed_products,
    )

    response = main.get_stock_status()

    assert response["failed_products"] == 1
    assert len(response["failed_product_details"]) == 1
    assert response["failed_product_details"][0]["barcode"] == "123456789"
    assert response["failed_product_details"][0]["attempts"] == 3
    assert response["failed_product_details"][0]["last_http_status"] == 400
    assert (
        response["failed_product_details"][0]["last_error"]
        == "Invalid stock request"
    )


def test_stock_status_handles_failed_product_query(monkeypatch):
    monkeypatch.setattr(main, "refresh_queue_monitoring", lambda: None)
    monkeypatch.setattr(main, "get_latest_sync_run", lambda: None)

    def raise_database_error(limit):
        raise RuntimeError("Simulated database error")

    monkeypatch.setattr(
        main,
        "get_failed_product_details",
        raise_database_error,
    )

    response = main.get_stock_status()

    assert response["failed_product_details"] == []
    assert response["sync_run_total_products"] == 0
