
import httpx
import pytest

from app.services.product_mapping_service import StockUpdate
from app.services.wildberries_stock_service import WildberriesStockService


WAREHOUSE_ID = 514789
BASE_URL = "https://training.example"
STOCK_URL = f"{BASE_URL}/api/v3/stocks/{WAREHOUSE_ID}"


def make_product(barcode="111111", chrt_id=101, quantity=10):
    return StockUpdate(
        barcode=barcode,
        chrt_id=chrt_id,
        nm_id=12345,
        vendor_code="TS-0001",
        quantity=quantity,
        barcodes=(barcode,),
    )


class FakeResponse:
    def __init__(self, status_code, body=None, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text
        self.headers = {"X-Request-ID": "test-request-id"}

    @property
    def is_success(self):
        return 200 <= self.status_code < 300

    def json(self):
        if self._body is None:
            raise ValueError("No JSON body")
        return self._body


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, json, timeout):
        self.calls.append({
            "method": method,
            "url": url,
            "payload": json,
            "timeout": timeout,
        })

        if not self.responses:
            raise AssertionError("Unexpected additional HTTP request")

        response = self.responses.pop(0)

        if isinstance(response, Exception):
            raise response

        return response


def make_service():
    return WildberriesStockService(
        base_url=BASE_URL,
        token="test-token",
        min_request_interval=0,
    )


def verified_stock(chrt_id=101, quantity=10):
    return FakeResponse(
        200,
        body={
            "stocks": [
                {
                    "chrtId": chrt_id,
                    "amount": quantity,
                }
            ]
        },
    )


def test_successful_individual_update_and_verification():
    client = FakeClient([
        FakeResponse(204),
        verified_stock(),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "succeeded"
    assert result.retryable is False
    assert result.requests_sent == 2
    assert result.http_status == 204

    assert len(client.calls) == 2

    assert client.calls[0]["method"] == "PUT"
    assert client.calls[0]["url"] == STOCK_URL
    assert client.calls[0]["payload"] == {
        "stocks": [
            {"chrtId": 101, "amount": 10}
        ]
    }

    assert client.calls[1]["method"] == "POST"
    assert client.calls[1]["url"] == STOCK_URL
    assert client.calls[1]["payload"] == {
        "chrtIds": [101]
    }


def test_each_product_is_sent_in_a_separate_put_request():
    service = make_service()

    products = [
        make_product("111111", 101, 10),
        make_product("222222", 102, 20),
    ]

    results = []

    for product in products:
        client = FakeClient([
            FakeResponse(204),
            verified_stock(product.chrt_id, product.quantity),
        ])

        results.append(
            service.update_and_verify(
                WAREHOUSE_ID,
                product,
                client=client,
            )
        )

        put_calls = [
            call for call in client.calls
            if call["method"] == "PUT"
        ]

        assert len(put_calls) == 1
        assert len(put_calls[0]["payload"]["stocks"]) == 1

    assert len(results) == 2
    assert all(item.status == "succeeded" for item in results)


def test_aggregated_barcodes_are_preserved():
    product = StockUpdate(
        barcode="111111",
        chrt_id=101,
        nm_id=12345,
        vendor_code="TS-0001",
        quantity=310,
        barcodes=("111111", "222222"),
    )

    client = FakeClient([
        FakeResponse(204),
        verified_stock(101, 310),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        product,
        client=client,
    )

    assert result.status == "succeeded"
    assert result.quantity == 310
    assert result.barcodes == ("111111", "222222")


def test_retries_can_be_scheduled_after_server_error():
    client = FakeClient([
        FakeResponse(500, text="Server error"),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert result.http_status == 500
    assert result.requests_sent == 1
    assert len(client.calls) == 1


def test_rate_limit_response_is_retryable():
    client = FakeClient([
        FakeResponse(429, text="Rate limit exceeded"),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert result.http_status == 429


def test_permanent_http_error_is_not_retryable():
    client = FakeClient([
        FakeResponse(401, text="Unauthorized"),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "failed"
    assert result.retryable is False
    assert result.http_status == 401


def test_network_error_is_retryable():
    client = FakeClient([
        httpx.ConnectError("Connection failed"),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert result.requests_sent == 1
    assert "Connection failed" in result.error


def test_verification_network_error_is_retryable():
    client = FakeClient([
        FakeResponse(204),
        httpx.ConnectError("Verification connection failed"),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert result.requests_sent == 2


def test_verification_stock_mismatch_is_retryable():
    client = FakeClient([
        FakeResponse(204),
        verified_stock(101, 5),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(quantity=10),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert "Stock mismatch" in result.error


def test_missing_product_in_verification_is_retryable():
    client = FakeClient([
        FakeResponse(204),
        FakeResponse(200, body={"stocks": []}),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert "was not returned" in result.error


def test_verification_http_error_is_classified():
    client = FakeClient([
        FakeResponse(204),
        FakeResponse(503, text="Service unavailable"),
    ])

    result = make_service().update_and_verify(
        WAREHOUSE_ID,
        make_product(),
        client=client,
    )

    assert result.status == "retry"
    assert result.retryable is True
    assert result.http_status == 503


def test_rejects_missing_token():
    service = WildberriesStockService(
        base_url=BASE_URL,
        token="",
    )

    with pytest.raises(ValueError, match="WB_API_TOKEN"):
        service.update_and_verify(
            WAREHOUSE_ID,
            make_product(),
        )


def test_rejects_invalid_warehouse():
    client = FakeClient([])
    
    with pytest.raises(ValueError, match="warehouse"):
        make_service().update_and_verify(
            0,
            make_product(),
            client=client,
        )


def test_rejects_invalid_chrt_id():
    client = FakeClient([])

    with pytest.raises(ValueError, match="chrtID"):
        make_service().update_and_verify(
            WAREHOUSE_ID,
            make_product(chrt_id=0),
            client=client,
        )


def test_rejects_negative_quantity():
    client = FakeClient([])

    with pytest.raises(ValueError, match="negative"):
        make_service().update_and_verify(
            WAREHOUSE_ID,
            make_product(quantity=-1),
            client=client,
        )
