"""Human-written baseline test suite covering all 12 semantic business rules."""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient

from sut.app.database import reset_and_seed_db
from sut.app.main import create_app


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    reset_and_seed_db()
    return TestClient(app)


def _auth_headers(client: TestClient) -> dict[str, str]:
    username = os.getenv("SUT_TEST_USER", "alice")
    password = os.getenv("SUT_TEST_PASS", "alice-pass")
    res = client.post("/auth/token", json={"username": username, "password": password})
    assert res.status_code == 200, "Auth token issuance must succeed"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_f01_stock_boundary_rejects_one_over_available(client: TestClient) -> None:
    headers = _auth_headers(client)
    prod = client.get("/products/1").json()
    res = client.post(
        "/orders",
        headers=headers,
        json={"items": [{"product_id": 1, "quantity": prod["stock_available"] + 1}]},
    )
    assert res.status_code in (400, 422), "Order exceeding stock by 1 must be rejected"


def test_f02_pagination_bounds_enforced(client: TestClient) -> None:
    assert client.get("/products?limit=0").status_code == 422, "limit=0 must fail validation"
    assert client.get("/products?limit=101").status_code == 422, "limit=101 must fail validation"


def test_f03_coupon_boundary_valid_from_equals_valid_until_rejected(client: TestClient) -> None:
    headers = _auth_headers(client)
    res = client.post("/coupons/apply", headers=headers, json={"code": "BOUNDARY50", "subtotal": 100.0})
    assert res.status_code == 400, "Boundary-expired coupon must be rejected"


def test_f04_order_total_independent_math_formula(client: TestClient) -> None:
    headers = _auth_headers(client)
    res = client.post(
        "/orders",
        headers=headers,
        json={"items": [{"product_id": 2, "quantity": 2}], "coupon_code": "SAVE10"},
    )
    assert res.status_code == 201, "Valid order must return 201"
    body = res.json()
    expected_subtotal = 100.0
    expected_discount = 10.0
    expected_tax = 9.0
    expected_shipping = 15.0
    expected_total = expected_subtotal - expected_discount + expected_tax + expected_shipping
    assert abs(body["order_total"] - expected_total) < 0.01, "Order total must match independent formula"


def test_f05_line_item_sum_matches_discounted_subtotal(client: TestClient) -> None:
    headers = _auth_headers(client)
    res = client.post(
        "/orders",
        headers=headers,
        json={"items": [{"product_id": 2, "quantity": 1}, {"product_id": 3, "quantity": 1}], "coupon_code": "SAVE15"},
    )
    assert res.status_code == 201
    body = res.json()
    line_sum = sum(item["final_price"] for item in body["items"])
    expected_discounted_subtotal = round(body["subtotal"] - body["discount_amount"], 2)
    assert abs(line_sum - expected_discounted_subtotal) <= 0.02, "Line item sum must match discounted subtotal"


def test_f06_sort_price_descending_order(client: TestClient) -> None:
    res = client.get("/products?sort_by=price&order=desc")
    assert res.status_code == 200
    prices = [p["price"] for p in res.json()]
    assert prices == sorted(prices, reverse=True), "Prices must be sorted descending"


def test_f07_expired_coupon_rejected_not_zero_discount(client: TestClient) -> None:
    headers = _auth_headers(client)
    res = client.post("/coupons/apply", headers=headers, json={"code": "EXPIRED20", "subtotal": 200.0})
    assert res.status_code == 400, "Expired coupon must return 400"


def test_f08_cannot_cancel_shipped_order(client: TestClient) -> None:
    headers = _auth_headers(client)
    res = client.patch("/orders/1/cancel", headers=headers)
    assert res.status_code in (400, 409), "SHIPPED order cancellation must be rejected"


def test_f09_order_creation_decrements_db_stock(client: TestClient) -> None:
    headers = _auth_headers(client)
    before = client.get("/products/2").json()["stock_available"]
    res = client.post("/orders", headers=headers, json={"items": [{"product_id": 2, "quantity": 3}]})
    assert res.status_code == 201
    after = client.get("/products/2").json()["stock_available"]
    assert after == before - 3, "Database stock must decrease by ordered quantity"


def test_f10_order_cancel_persists_in_db(client: TestClient) -> None:
    headers = _auth_headers(client)
    created = client.post("/orders", headers=headers, json={"items": [{"product_id": 2, "quantity": 1}]}).json()
    cancelled = client.patch(f"/orders/{created['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    fetched = client.get(f"/orders/{created['id']}", headers=headers).json()
    assert fetched["status"] == "CANCELLED", "Cancelled status must persist in DB"


def test_f11_deleted_product_returns_404(client: TestClient) -> None:
    headers = _auth_headers(client)
    created = client.post(
        "/products",
        headers=headers,
        json={"sku": "SKU-TEMP", "name": "Temp Item", "price": 25.0, "stock_available": 3},
    ).json()
    del_res = client.delete(f"/products/{created['id']}", headers=headers)
    assert del_res.status_code == 200
    assert client.get(f"/products/{created['id']}").status_code == 404, "Deleted product must return 404"


def test_f12_idempotency_key_prevents_duplicate_order(client: TestClient) -> None:
    headers = {**_auth_headers(client), "Idempotency-Key": "idem-key-123"}
    before = client.get("/products/2").json()["stock_available"]
    r1 = client.post("/orders", headers=headers, json={"items": [{"product_id": 2, "quantity": 2}]})
    r2 = client.post("/orders", headers=headers, json={"items": [{"product_id": 2, "quantity": 2}]})
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"], "Idempotent replay must return same order ID"
    after = client.get("/products/2").json()["stock_available"]
    assert after == before - 2, "Stock must be decremented only once"
