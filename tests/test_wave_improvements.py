"""Regression tests for Wave 1-3 improvements in t-apit-evalbench."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

import httpx
import pytest
from fastapi.testclient import TestClient

from evalbench.py_suite_auditor import audit_python_suite
from evalbench.ts_playwright_certifier import certify_playwright_suite
from generators.llm_client import _post_with_retry, estimate_cost_usd
from generators.runner import generate_and_extract, render_prompt
from harness.pytest_executor import execute_suite_against_benchmark
from harness.schemathesis_baseline import run_schemathesis_baseline
from metrics.istqb_ai_metrics import compute_margin_of_error
from metrics.smell_security_scanner import scan_test_suite
from sut.app.database import reset_and_seed_db
from sut.app.main import create_app


def test_subprocess_sandbox_hides_host_secrets_and_generates_conftest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-should-never-leak-to-ai-code")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSySecretShouldNeverLeak")
    code = """
import os

def test_env_is_sanitized_and_conftest_fixtures_work(client, auth_headers):
    assert "OPENAI_API_KEY" not in os.environ
    assert "GEMINI_API_KEY" not in os.environ
    r = client.get("/products", headers=auth_headers)
    assert r.status_code == 200
"""
    res = execute_suite_against_benchmark(
        code,
        repetitions=1,
        fault_ids=(),
        executor_mode="subprocess",
    )
    assert res.passed_clean_s0 is True
    assert res.nfr == 1.0


def test_subprocess_timeout_returns_failed_outcome_without_crashing() -> None:
    code = """
import time

def test_hangs(client):
    time.sleep(5)
    assert client.get("/health").status_code == 200
"""
    res = execute_suite_against_benchmark(
        code,
        repetitions=1,
        fault_ids=(),
        executor_mode="subprocess",
        timeout_seconds=1,
    )
    assert res.passed_clean_s0 is False
    assert res.raw_pass_rate_s0 == 0.0
    assert res.nfr == 0.0


def test_all_failing_suite_has_zero_nfr_not_one() -> None:
    bad_code = """
def test_always_fails(client):
    assert client.get("/health").status_code == 500
"""
    res = execute_suite_against_benchmark(
        bad_code,
        repetitions=3,
        fault_ids=(),
        executor_mode="inprocess",
    )
    assert res.raw_pass_rate_s0 == 0.0
    assert res.nfr == 0.0


def test_inprocess_supports_class_test_suites() -> None:
    cls_code = """
class TestOrderHealth:
    def test_health(self, client):
        assert client.get("/health").status_code == 200
"""
    res = execute_suite_against_benchmark(
        cls_code,
        repetitions=1,
        fault_ids=(),
        executor_mode="inprocess",
    )
    assert res.passed_clean_s0 is True


def test_order_inventory_enforces_bola_tenant_isolation() -> None:
    app = create_app()
    reset_and_seed_db()
    client = TestClient(app)
    bob_tok = client.post(
        "/auth/token", json={"username": "bob", "password": "bob-pass"}
    ).json()["access_token"]
    bob_headers = {"Authorization": f"Bearer {bob_tok}"}
    # Seeded order #1 belongs to alice; bob must get 403
    assert client.get("/orders/1", headers=bob_headers).status_code == 403
    assert client.patch("/orders/1/cancel", headers=bob_headers).status_code == 403


def test_scanner_handles_pytest_raises_domain_enums_and_commented_secrets() -> None:
    code = """
# AKIAIOSFODNN7EXAMPLE in comment should be ignored
import pytest

def test_raises_and_enum():
    status = "PAID"
    assert status in ("PENDING", "PAID", "SHIPPED", "DELIVERED")
    with pytest.raises(ValueError):
        int("nope")
"""
    rep = scan_test_suite(code)
    assert rep.empty_tests == 0
    assert rep.tautological_oracles == 0
    assert rep.hardcoded_secrets == 0


def test_student_t_margin_of_error_wider_than_normal_z_for_small_n() -> None:
    vals = [0.8, 0.85, 0.9, 0.82, 0.88]
    t_res = compute_margin_of_error(vals)
    z_res = compute_margin_of_error(vals, confidence_z=1.96)
    assert t_res["moe_95_cl"] > z_res["moe_95_cl"]


def test_petclinic_prompt_context_and_schemathesis() -> None:
    prompt = render_prompt("combined", "GET /api/pets", sut_name="petclinic")
    assert "PetClinic" in prompt
    assert "F01-F12" not in prompt
    rep = run_schemathesis_baseline(max_examples_per_op=1, sut_name="petclinic")
    assert rep.schema_checks_s0 > 0
    assert rep.semantic_faults_tested == 4


def test_llm_retry_and_pricing_override(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def _fake_post(url: str, **kwargs):
        calls["n"] += 1
        req = httpx.Request("POST", url)
        if calls["n"] == 1:
            return httpx.Response(429, request=req, headers={"Retry-After": "0.01"})
        return httpx.Response(200, request=req, json={"ok": True})

    monkeypatch.setattr("generators.llm_client.httpx.post", _fake_post)
    resp = _post_with_retry("http://localhost:11434/api/generate", json_body={})
    assert resp.status_code == 200
    assert calls["n"] == 2

    monkeypatch.setenv("EVALBENCH_PRICING_JSON", '{"custom-model": [2.0, 4.0]}')
    assert estimate_cost_usd("custom-model", 1_000_000, 500_000) == 4.0


def test_runner_extracts_multiple_fenced_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    from generators.llm_client import GenerationResponse

    monkeypatch.setattr(
        "generators.runner.generate_test_suite",
        lambda **kwargs: GenerationResponse(
            raw_text="```python\nx = 1\n```\ntext\n```python\ny = 2\n```",
            prompt_tokens=10,
            completion_tokens=10,
            estimated_cost_usd=0.0,
        ),
    )
    ext = generate_and_extract(
        provider="replay",
        model_id="m",
        strategy="zero_shot",
        openapi_summary="",
    )
    assert ext.msr == 1.0
    assert ext.csr == 1.0
    assert "x = 1" in ext.extracted_code and "y = 2" in ext.extracted_code


def test_certifier_empty_gates_fails_and_sarif_has_start_line(tmp_path: Path) -> None:
    suite_dir = tmp_path / "suite"
    suite_dir.mkdir()
    (suite_dir / "sample.spec.ts").write_text(
        """
import { expect, test } from "@playwright/test";
const k = { Schema: "Schema.parse", t: "traceparent", d: "no-business-rules", u: "UNKNOWN", a: "BOLA", b: "BOPLA", c: "BFLA", m: "POLICY_HITL_REQUIRED", p: "POLICY_PROMPT_INJECTION_BLOCKED" };
test("tautology", async () => {
  expect(k).toEqual(k);
});
""",
        encoding="utf-8",
    )
    gates_file = tmp_path / "empty_gates.json"
    gates_file.write_text(json.dumps({"all_passed": False, "gates": []}), encoding="utf-8")
    out_dir = tmp_path / "out"
    code = certify_playwright_suite(
        suite_dir, out_dir, gates_summary_path=gates_file, emit_sarif=True
    )
    assert code == 1
    sarif = json.loads((out_dir / "unified_governance_report.sarif.json").read_text(encoding="utf-8"))
    assert sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1


def test_audit_python_execute_and_sarif_start_line(tmp_path: Path) -> None:
    suite = tmp_path / "test_sample.py"
    suite.write_text(
        """
def test_ok():
    assert 1 + 1 == 2

def test_empty():
    x = 1
""",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    rc = audit_python_suite(suite, out, enforce_gate=True, emit_sarif=True, execute=True)
    assert rc == 1
    rep = json.loads((out / "python_audit_report.json").read_text(encoding="utf-8"))
    assert rep["mode"] == "executed_pytest"
    sarif = json.loads((out / "python_audit_report.sarif.json").read_text(encoding="utf-8"))
    assert sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1


def test_container_configs_are_valid_and_non_root() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    dockerfile = (repo_root / "Dockerfile").read_text(encoding="utf-8")
    assert "AS runtime" in dockerfile
    assert "AS test" in dockerfile
    assert "USER appuser" in dockerfile

    compose = yaml.safe_load((repo_root / "docker-compose.yml").read_text(encoding="utf-8"))
    assert "services" in compose
    assert "evalbench" in compose["services"]
    assert "postgres" in compose["services"]


def test_resolve_coverage_source_matches_imported_package() -> None:
    import sut.app
    import sut.external_petclinic
    from harness.pytest_executor import _resolve_coverage_source

    assert Path(_resolve_coverage_source("sut/app")) == Path(sut.app.__file__).resolve().parent
    assert (
        Path(_resolve_coverage_source("sut/external_petclinic"))
        == Path(sut.external_petclinic.__file__).resolve().parent
    )
