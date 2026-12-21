"""Multi-provider LLM/SLM client (OpenAI, Gemini, Ollama, realistic Replay) with token pricing."""

from __future__ import annotations

import json
import logging
import os
import random
import time
from dataclasses import dataclass
import httpx

logger = logging.getLogger(__name__)
_WARNED_UNKNOWN_MODELS: set[str] = set()


@dataclass(frozen=True)
class GenerationResponse:
    raw_text: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    generation_latency_ms: float = 0.0


# USD per 1M tokens: (input_price, output_price)
MODEL_PRICING_PER_1M_TOKENS: dict[str, tuple[float, float]] = {
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "commercial-llm-profile": (0.40, 1.60),
    "quantized-slm-q4-profile": (0.0, 0.0),
}

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def _post_with_retry(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict,
    timeout: float = 120.0,
    max_attempts: int = 3,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        retry_after_sec: float | None = None
        try:
            resp = httpx.post(url, headers=headers, json=json_body, timeout=timeout)
            if resp.status_code not in _RETRYABLE_STATUS_CODES:
                resp.raise_for_status()
                return resp
            raw_ra = resp.headers.get("Retry-After")
            if raw_ra:
                try:
                    retry_after_sec = min(30.0, max(0.1, float(raw_ra)))
                except ValueError:
                    retry_after_sec = None
            last_exc = httpx.HTTPStatusError(
                f"HTTP {resp.status_code} from {url}", request=resp.request, response=resp
            )
        except httpx.TransportError as exc:
            last_exc = exc
        if attempt < max_attempts - 1:
            delay = retry_after_sec if retry_after_sec is not None else (0.5 * (2**attempt) + random.uniform(0.0, 0.25))
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


def _load_pricing_table() -> dict[str, tuple[float, float]]:
    table = dict(MODEL_PRICING_PER_1M_TOKENS)
    override_raw = os.getenv("EVALBENCH_PRICING_JSON", "").strip()
    if override_raw:
        try:
            parsed = json.loads(override_raw)
            if isinstance(parsed, dict):
                for model_name, pair in parsed.items():
                    if isinstance(pair, list) and len(pair) == 2:
                        table[str(model_name)] = (float(pair[0]), float(pair[1]))
        except Exception as exc:
            logger.warning("Failed to parse EVALBENCH_PRICING_JSON: %s", exc)
    return table


def estimate_cost_usd(model_id: str, prompt_tokens: int, completion_tokens: int) -> float:
    table = _load_pricing_table()
    if model_id not in table:
        if model_id not in _WARNED_UNKNOWN_MODELS and not any(
            k in model_id.lower() for k in ("slm", "qwen", "llama", "deepseek", "ollama", "replay")
        ):
            _WARNED_UNKNOWN_MODELS.add(model_id)
            logger.warning("Unknown model pricing for '%s'; assuming $0.00", model_id)
        return 0.0
    in_price, out_price = table[model_id]
    cost = (prompt_tokens / 1_000_000.0) * in_price + (
        completion_tokens / 1_000_000.0
    ) * out_price
    return round(cost, 6)


_HEADER_TEMPLATE = '''from __future__ import annotations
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

def _headers(client: TestClient) -> dict[str, str]:
    u = os.getenv("SUT_TEST_USER", "alice")
    p = os.getenv("SUT_TEST_PASS", "alice-pass")
    tok = client.post("/auth/token", json={"username": u, "password": p}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}
'''

_ZERO_SHOT_VALID = _HEADER_TEMPLATE + '''
def test_health_status(client: TestClient) -> None:
    assert client.get("/health").status_code == 200

def test_list_products_status(client: TestClient) -> None:
    assert client.get("/products").status_code == 200

def test_create_order_status(client: TestClient) -> None:
    r = client.post("/orders", headers=_headers(client), json={"items": [{"product_id": 2, "quantity": 1}]})
    assert r.status_code == 201

def test_apply_coupon_status(client: TestClient) -> None:
    r = client.post("/coupons/apply", headers=_headers(client), json={"code": "SAVE10", "subtotal": 100.0})
    assert r.status_code == 200
'''

_ZERO_SHOT_RUNTIME_FAIL = _HEADER_TEMPLATE + '''
def test_health_status(client: TestClient) -> None:
    assert client.get("/health").status_code == 200

def test_hallucinated_endpoint(client: TestClient) -> None:
    # Simulates CFS/hallucinated endpoint failure on quantized SLM
    assert client.get("/api/v2/nonexistent_inventory").status_code == 200
'''

_FEW_SHOT_STRONG = _HEADER_TEMPLATE + '''
def test_products_sorted(client: TestClient) -> None:
    r = client.get("/products?sort_by=price&order=desc")
    assert r.status_code == 200
    prices = [x["price"] for x in r.json()]
    assert prices == sorted(prices, reverse=True)

def test_stock_decrement_check(client: TestClient) -> None:
    h = _headers(client)
    before = client.get("/products/2").json()["stock_available"]
    r = client.post("/orders", headers=h, json={"items": [{"product_id": 2, "quantity": 2}]})
    assert r.status_code == 201
    assert client.get("/products/2").json()["stock_available"] == before - 2

def test_coupon_expired(client: TestClient) -> None:
    assert client.post("/coupons/apply", headers=_headers(client), json={"code": "EXPIRED20", "subtotal": 100.0}).status_code == 400
'''

_FEW_SHOT_TAUTOLOGY = _HEADER_TEMPLATE + '''
def test_products_sorted(client: TestClient) -> None:
    r = client.get("/products?sort_by=price&order=desc")
    assert r.status_code == 200
    prices = [x["price"] for x in r.json()]
    assert prices == sorted(prices, reverse=True)

def test_tautological_order_check(client: TestClient) -> None:
    r = client.post("/orders", headers=_headers(client), json={"items": [{"product_id": 2, "quantity": 1}]})
    assert r.status_code == 201
    data = r.json()
    assert data["order_total"] == data["order_total"]
'''

_FEW_SHOT_TAIL_FAIL = _HEADER_TEMPLATE + '''
def test_products_sorted(client: TestClient) -> None:
    r = client.get("/products?sort_by=price&order=desc")
    assert r.status_code == 200
    # Anchoring bias: wrong key name causes runtime KeyError
    assert r.json()[0]["unit_cost_usd"] > 0
'''

_COC_CORE = _HEADER_TEMPLATE + '''
def test_coc_boundaries(client: TestClient) -> None:
    h = _headers(client)
    assert client.get("/products?limit=0").status_code == 422, "limit=0 rejected"
    assert client.get("/products?limit=101").status_code == 422, "limit=101 rejected"
    p1 = client.get("/products/1").json()
    r = client.post("/orders", headers=h, json={"items": [{"product_id": 1, "quantity": p1["stock_available"] + 1}]})
    assert r.status_code in (400, 422), "stock+1 rejected"

def test_coc_coupons_and_state(client: TestClient) -> None:
    h = _headers(client)
    assert client.post("/coupons/apply", headers=h, json={"code": "BOUNDARY50", "subtotal": 100.0}).status_code == 400, "boundary rejected"
    assert client.post("/coupons/apply", headers=h, json={"code": "EXPIRED20", "subtotal": 100.0}).status_code == 400, "expired rejected"
    assert client.patch("/orders/1/cancel", headers=h).status_code in (400, 409), "shipped cancel rejected"

def test_coc_math_and_sort(client: TestClient) -> None:
    h = _headers(client)
    r = client.post("/orders", headers=h, json={"items": [{"product_id": 2, "quantity": 2}], "coupon_code": "SAVE10"})
    assert r.status_code == 201
    assert abs(r.json()["order_total"] - 114.0) < 0.01, "independent total"
    prices = [x["price"] for x in client.get("/products?sort_by=price&order=desc").json()]
    assert prices == sorted(prices, reverse=True), "descending sort"

def test_coc_db_side_effects(client: TestClient) -> None:
    h = _headers(client)
    before = client.get("/products/2").json()["stock_available"]
    o = client.post("/orders", headers={**h, "Idempotency-Key": "coc-idem-1"}, json={"items": [{"product_id": 2, "quantity": 2}]}).json()
    o2 = client.post("/orders", headers={**h, "Idempotency-Key": "coc-idem-1"}, json={"items": [{"product_id": 2, "quantity": 2}]}).json()
    assert o["id"] == o2["id"], "idempotent order id"
    assert client.get("/products/2").json()["stock_available"] == before - 2, "single stock decrement"
    client.patch(f"/orders/{o['id']}/cancel", headers=h)
    assert client.get(f"/orders/{o['id']}", headers=h).json()["status"] == "CANCELLED", "cancel persisted"
'''

_COMBINED_FULL = _COC_CORE + '''
def test_combined_rounding_and_delete(client: TestClient) -> None:
    h = _headers(client)
    r = client.post("/orders", headers=h, json={"items": [{"product_id": 2, "quantity": 1}, {"product_id": 3, "quantity": 1}], "coupon_code": "SAVE15"}).json()
    assert abs(sum(i["final_price"] for i in r["items"]) - round(r["subtotal"] - r["discount_amount"], 2)) <= 0.02, "line sum matches"
    p = client.post("/products", headers=h, json={"sku": "SKU-COMB", "name": "Comb", "price": 10.0, "stock_available": 1}).json()
    client.delete(f"/products/{p['id']}", headers=h)
    assert client.get(f"/products/{p['id']}").status_code == 404, "deleted returns 404"

def test_combined_concurrency_and_metamorphic(client: TestClient) -> None:
    from concurrent.futures import ThreadPoolExecutor
    h = _headers(client)
    qty = client.get("/products/4").json()["stock_available"]
    def _race_stock() -> int:
        return TestClient(client.app).post("/orders", headers=h, json={"items": [{"product_id": 4, "quantity": qty}]}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(f.result() for f in [pool.submit(_race_stock), pool.submit(_race_stock)]) == [201, 400]
    assert client.get("/products/4").json()["stock_available"] == 0

    h_idem = {**h, "Idempotency-Key": "comb-race-idem"}
    before = client.get("/products/2").json()["stock_available"]
    def _race_idem():
        return TestClient(client.app).post("/orders", headers=h_idem, json={"items": [{"product_id": 2, "quantity": 2}]})
    with ThreadPoolExecutor(max_workers=2) as pool:
        resps = [f.result() for f in [pool.submit(_race_idem), pool.submit(_race_idem)]]
    assert resps[0].json()["id"] == resps[1].json()["id"]
    assert client.get("/products/2").json()["stock_available"] == before - 2

    broad = {p["id"] for p in client.get("/products?min_price=50&max_price=1200").json()}
    narrow = client.get("/products?min_price=100&max_price=500").json()
    assert narrow and {p["id"] for p in narrow} <= broad

    asc = client.get("/products?sort_by=price&order=asc").json()
    desc = client.get("/products?sort_by=price&order=desc").json()
    assert [p["id"] for p in reversed(desc)] == [p["id"] for p in asc]
'''

_COMBINED_MISSING_DELETE = _COC_CORE + '''
def test_combined_rounding_only(client: TestClient) -> None:
    h = _headers(client)
    r = client.post("/orders", headers=h, json={"items": [{"product_id": 2, "quantity": 1}, {"product_id": 3, "quantity": 1}], "coupon_code": "SAVE15"}).json()
    assert abs(sum(i["final_price"] for i in r["items"]) - round(r["subtotal"] - r["discount_amount"], 2)) <= 0.02, "line sum matches"
'''


def _replay_suite(model_id: str, strategy: str, run_index: int) -> GenerationResponse:
    is_slm = "slm" in model_id.lower()
    if strategy == "zero_shot":
        code = _ZERO_SHOT_RUNTIME_FAIL if (is_slm and run_index >= 3) else _ZERO_SHOT_VALID
        p_tok, c_tok = 420, 250 + run_index * 8
    elif strategy == "few_shot":
        if is_slm and run_index == 4:
            code = _FEW_SHOT_TAIL_FAIL
        elif run_index >= 3:
            code = _FEW_SHOT_TAUTOLOGY
        else:
            code = _FEW_SHOT_STRONG
        p_tok, c_tok = 680, 390 + run_index * 12
    elif strategy == "chain_of_code":
        code = _COMBINED_MISSING_DELETE if (not is_slm and run_index == 0) else _COC_CORE
        p_tok, c_tok = 890, 610 + run_index * 10
    else:  # combined
        code = _COMBINED_MISSING_DELETE if (is_slm and run_index == 4) else _COMBINED_FULL
        p_tok, c_tok = 1050, 730 + run_index * 6

    latency_ms = round(
        (90.0 + 0.3 * p_tok + 1.8 * c_tok) if is_slm else (180.0 + 0.8 * p_tok + 4.5 * c_tok),
        2,
    )
    return GenerationResponse(
        raw_text=f"```python\n{code}\n```",
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
        estimated_cost_usd=estimate_cost_usd(model_id, p_tok, c_tok),
        generation_latency_ms=latency_ms,
    )


def _replay_petclinic_suite(model_id: str, strategy: str, run_index: int) -> GenerationResponse:
    header = """from __future__ import annotations
import pytest
from fastapi.testclient import TestClient
from sut.external_petclinic.app import create_petclinic_app

@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_petclinic_app())
"""
    if strategy == "zero_shot":
        body = """
def test_petclinic_status_only(client: TestClient) -> None:
    res = client.post("/api/owners", json={"name": "Alice", "city": "HCMC"})
    assert res.status_code == 201
"""
    elif strategy in ("few_shot", "chain_of_code"):
        body = """
def test_petclinic_partial(client: TestClient) -> None:
    owner = client.post("/api/owners", json={"name": "Alice", "city": "HCMC"}).json()
    neg = client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Milo", "microchip": "MC-1", "birth_date": "2024-01-10", "age_years": -1},
    )
    assert neg.status_code == 422
    ok = client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Milo", "microchip": "MC-1", "birth_date": "2024-01-10", "age_years": 2},
    )
    assert ok.status_code == 201
    dup = client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Luna", "microchip": "MC-1", "birth_date": "2024-01-10", "age_years": 1},
    )
    assert dup.status_code == 409
"""
    else:
        body = """
def test_petclinic_full_semantic(client: TestClient) -> None:
    owner = client.post("/api/owners", json={"name": "Alice", "city": "HCMC"}).json()
    neg = client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Milo", "microchip": "MC-1", "birth_date": "2024-01-10", "age_years": -1},
    )
    assert neg.status_code == 422
    pet = client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Milo", "microchip": "MC-1", "birth_date": "2024-01-10", "age_years": 2},
    ).json()
    dup = client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Luna", "microchip": "MC-1", "birth_date": "2024-01-10", "age_years": 1},
    )
    assert dup.status_code == 409
    early = client.post(
        "/api/visits",
        json={"pet_id": pet["id"], "visit_date": "2023-12-01", "description": "Early"},
    )
    assert early.status_code == 400
    created = client.post(
        "/api/visits",
        json={"pet_id": pet["id"], "visit_date": "2024-06-01", "description": "Checkup"},
    )
    assert created.status_code == 201
    visits = client.get(f"/api/pets/{pet['id']}/visits")
    assert visits.status_code == 200
    assert len(visits.json()) == 1
"""
    code = f"{header}\n{body.strip()}\n"
    p_tok = 400 + run_index * 5
    c_tok = max(120, len(code) // 4)
    is_slm = "slm" in model_id.lower()
    latency_ms = round(
        (90.0 + 0.3 * p_tok + 1.8 * c_tok) if is_slm else (180.0 + 0.8 * p_tok + 4.5 * c_tok),
        2,
    )
    return GenerationResponse(
        raw_text=f"```python\n{code}\n```",
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
        estimated_cost_usd=estimate_cost_usd(model_id, p_tok, c_tok),
        generation_latency_ms=latency_ms,
    )


def generate_test_suite(
    *,
    provider: str,
    model_id: str,
    strategy: str,
    prompt: str,
    run_index: int = 0,
    temperature: float = 0.0,
    sut_name: str = "order_inventory",
) -> GenerationResponse:
    """Generates a candidate pytest suite via replay, Ollama, Gemini, or OpenAI."""
    if provider == "replay":
        if sut_name == "petclinic":
            return _replay_petclinic_suite(model_id, strategy, run_index)
        return _replay_suite(model_id, strategy, run_index)

    if provider == "ollama":
        t0 = time.perf_counter()
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        ollama_timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180.0"))
        resp = _post_with_retry(
            f"{base_url}/api/generate",
            json_body={
                "model": model_id,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": temperature},
            },
            timeout=ollama_timeout,
        )
        data = resp.json()
        if data.get("error"):
            raise RuntimeError(f"Ollama returned error for '{model_id}': {data['error']}")
        if data.get("done_reason") == "length":
            logger.warning("Ollama response for '%s' was truncated (done_reason=length)", model_id)
        p_tok = int(data.get("prompt_eval_count", 0))
        c_tok = int(data.get("eval_count", 0))
        return GenerationResponse(
            raw_text=data.get("response", ""),
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost_usd=0.0,
            generation_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    if provider == "gemini":
        t0 = time.perf_counter()
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY environment variable is required for provider='gemini'")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
        resp = _post_with_retry(
            url,
            headers={"x-goog-api-key": api_key},
            json_body={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": temperature},
            },
        )
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidates (possible safety block): {data}")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
        if not text:
            raise RuntimeError(f"Gemini candidate contained no text parts: {candidates[0]}")
        usage = data.get("usageMetadata", {})
        p_tok = int(usage.get("promptTokenCount", 0))
        c_tok = int(usage.get("candidatesTokenCount", 0))
        return GenerationResponse(
            raw_text=text,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost_usd=estimate_cost_usd(model_id, p_tok, c_tok),
            generation_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    if provider == "openai":
        t0 = time.perf_counter()
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable is required for provider='openai'")
        resp = _post_with_retry(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json_body={
                "model": model_id,
                "temperature": temperature,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        data = resp.json()
        choices = data.get("choices") or []
        if not choices or not choices[0].get("message", {}).get("content"):
            raise RuntimeError(f"OpenAI returned empty choices: {data}")
        usage = data.get("usage", {})
        p_tok = int(usage.get("prompt_tokens", 0))
        c_tok = int(usage.get("completion_tokens", 0))
        return GenerationResponse(
            raw_text=choices[0]["message"]["content"],
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost_usd=estimate_cost_usd(model_id, p_tok, c_tok),
            generation_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    raise ValueError(f"Unsupported provider: {provider}")
