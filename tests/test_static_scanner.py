"""Unit tests for static smell, oracle anti-pattern, and secret scanner."""

from __future__ import annotations

from metrics.smell_security_scanner import scan_test_suite


def test_scanner_detects_empty_tautological_and_secrets() -> None:
    bad_suite = '''
TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhZG1pbiJ9"

def test_empty():
    x = 1 + 1

def test_tautology():
    res = {"total": 100}
    assert res["total"] == res["total"]
    assert True

def test_status_only():
    r = client.get("http://localhost:8000/health")
    assert r.status_code == 200
'''
    rep = scan_test_suite(bad_suite)
    assert rep.total_tests == 3
    assert rep.empty_tests == 1
    assert rep.tautological_oracles == 2
    assert rep.status_only_tests == 1
    assert rep.hardcoded_secrets >= 1
    assert rep.hardcoded_urls == 1
    assert rep.hygiene_score <= 0.4


def test_scanner_clean_suite_high_hygiene() -> None:
    clean_suite = '''
def test_clean_order(client):
    res = client.post("/orders", json={"items": [{"product_id": 2, "quantity": 1}]})
    assert res.status_code == 201, "Order must be created"
    assert abs(res.json()["order_total"] - 70.0) < 0.01, "Independent math check"
'''
    rep = scan_test_suite(clean_suite)
    assert rep.empty_tests == 0
    assert rep.tautological_oracles == 0
    assert rep.hardcoded_secrets == 0
    assert rep.hygiene_score == 1.0


def test_negative_4xx_assertions_are_not_flagged_as_status_only() -> None:
    suite = '''
def test_negative_rejection(client):
    assert client.get("/products?limit=0").status_code == 422

def test_positive_only(client):
    assert client.get("/health").status_code == 200
'''
    rep = scan_test_suite(suite)
    assert rep.total_tests == 2
    assert rep.status_only_tests == 1


def test_scanner_counts_async_test_functions() -> None:
    async_suite = '''
async def test_async_clean(client):
    res = await client.get("/products")
    assert res.status_code == 200 and len(res.json()) > 0

async def test_async_empty():
    x = 42
'''
    rep = scan_test_suite(async_suite)
    assert rep.total_tests == 2
    assert rep.empty_tests == 1
