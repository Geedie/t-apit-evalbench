"""Unit tests for Wave 6 PR-Native Quality Gate: baseline regression & diff-aware auditing."""

from __future__ import annotations

import json
from pathlib import Path

from evalbench.baseline_gate import compare_quality_reports, run_baseline_comparison
from evalbench.py_suite_auditor import audit_python_suite
from evalbench.ts_playwright_certifier import certify_playwright_suite


def test_compare_quality_reports_unified_governance_pass_and_regressions() -> None:
    baseline = {
        "t_apit_abs": 0.92,
        "static_summary": {
            "empty_tests": 0,
            "tautological_oracles": 0,
            "hardcoded_secrets": 0,
        },
        "invariants": {"owasp_bola_g6": True, "otel_traceparent": True},
    }

    improved = {
        "t_apit_abs": 0.94,
        "static_summary": {
            "empty_tests": 0,
            "tautological_oracles": 0,
            "hardcoded_secrets": 0,
        },
        "invariants": {"owasp_bola_g6": True, "otel_traceparent": True},
    }
    res_ok = compare_quality_reports(improved, baseline)
    assert res_ok.passed is True
    assert res_ok.t_apit_delta == 0.02
    assert res_ok.violations == []

    regressed_score = {
        **baseline,
        "t_apit_abs": 0.85,
    }
    res_score = compare_quality_reports(regressed_score, baseline, max_t_apit_drop=0.02)
    assert res_score.passed is False
    assert any("T-APIT_abs regressed" in v for v in res_score.violations)

    regressed_secret = {
        **baseline,
        "static_summary": {
            "empty_tests": 0,
            "tautological_oracles": 1,
            "hardcoded_secrets": 1,
        },
    }
    res_sec = compare_quality_reports(regressed_secret, baseline)
    assert res_sec.passed is False
    assert any("hardcoded_secrets increased" in v for v in res_sec.violations)
    assert any("tautological_oracles increased" in v for v in res_sec.violations)

    regressed_inv = {
        **baseline,
        "invariants": {"owasp_bola_g6": False, "otel_traceparent": True},
    }
    res_inv = compare_quality_reports(regressed_inv, baseline)
    assert res_inv.passed is False
    assert any("owasp_bola_g6" in v for v in res_inv.violations)


def test_compare_quality_reports_benchmark_summary_oes_drop(tmp_path: Path) -> None:
    baseline = {
        "best_configuration": {
            "metrics": {"t_apit_abs": 0.90, "oes": 0.88},
            "static_scan": {"empty_tests": 0, "tautological_oracles": 0, "hardcoded_secrets": 0},
        }
    }
    current = {
        "best_configuration": {
            "metrics": {"t_apit_abs": 0.89, "oes": 0.80},
            "static_scan": {"empty_tests": 0, "tautological_oracles": 0, "hardcoded_secrets": 0},
        }
    }
    b_path = tmp_path / "base.json"
    c_path = tmp_path / "cur.json"
    out_dir = tmp_path / "out"
    b_path.write_text(json.dumps(baseline), encoding="utf-8")
    c_path.write_text(json.dumps(current), encoding="utf-8")

    code, payload = run_baseline_comparison(c_path, b_path, out_dir, max_t_apit_drop=0.02, max_oes_drop=0.02)
    assert code == 1
    assert payload["passed"] is False
    assert payload["oes_delta"] == -0.08
    assert (out_dir / "baseline_regression_report.json").exists()
    assert (out_dir / "baseline_regression_report.md").exists()


def test_audit_python_suite_changed_files_filtering(tmp_path: Path) -> None:
    suite_dir = tmp_path / "py_tests"
    suite_dir.mkdir()
    good_test = suite_dir / "test_good.py"
    good_test.write_text(
        "def test_create_order(client):\n"
        "    resp = client.post('/orders', json={'item': 'book', 'qty': 1})\n"
        "    assert resp.status_code == 201\n"
        "    assert resp.json()['status'] == 'created'\n",
        encoding="utf-8",
    )
    bad_test = suite_dir / "test_bad.py"
    bad_test.write_text("def test_empty():\n    pass\n", encoding="utf-8")

    # Diff only touches test_good.py -> passes
    out_good = tmp_path / "out_good"
    rc_good = audit_python_suite(
        suite_dir, out_good, enforce_gate=True, emit_sarif=True, changed_files=[good_test]
    )
    assert rc_good == 0
    rep_good = json.loads((out_good / "python_audit_report.json").read_text(encoding="utf-8"))
    assert rep_good["scope"] == "changed_files"
    assert rep_good["files_count"] == 1

    # Diff only touches unrelated README.md -> graceful pass with 0 files
    out_none = tmp_path / "out_none"
    rc_none = audit_python_suite(
        suite_dir,
        out_none,
        enforce_gate=True,
        emit_sarif=True,
        changed_files=[tmp_path / "README.md"],
    )
    assert rc_none == 0
    rep_none = json.loads((out_none / "python_audit_report.json").read_text(encoding="utf-8"))
    assert rep_none["skipped_reason"] == "no_matching_test_files"


def test_certify_playwright_suite_changed_files_filtering(tmp_path: Path) -> None:
    suite_dir = tmp_path / "ts_tests"
    suite_dir.mkdir()
    good_spec = suite_dir / "orders.spec.ts"
    good_spec.write_text(
        "import { test, expect } from '@playwright/test';\n"
        "test('validates order payload', async ({ request }) => {\n"
        "  const res = await request.get('/api/v1/orders');\n"
        "  expect(res.status()).toBe(200);\n"
        "  const body = await res.json();\n"
        "  expect(body.items.length).toBeGreaterThan(0);\n"
        "});\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out_ts"
    rc = certify_playwright_suite(
        suite_dir, out_dir, emit_sarif=True, changed_files=[good_spec]
    )
    assert rc == 0
    rep = json.loads((out_dir / "unified_governance_report.json").read_text(encoding="utf-8"))
    assert rep["scope"] == "changed_files"
    assert rep["spec_files_count"] == 1

    out_skip = tmp_path / "out_ts_skip"
    rc_skip = certify_playwright_suite(
        suite_dir, out_skip, emit_sarif=True, changed_files=[tmp_path / "docs.md"]
    )
    assert rc_skip == 0
    rep_skip = json.loads((out_skip / "unified_governance_report.json").read_text(encoding="utf-8"))
    assert rep_skip["skipped_reason"] == "no_matching_spec_files"
