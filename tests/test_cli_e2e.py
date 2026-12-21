"""End-to-end tests for isolated DB environment, T-APIT EvalBench CLI, and charts."""

from __future__ import annotations

import json
from pathlib import Path

from evalbench.cli import _build_openapi_summary, run_benchmark
from generators.llm_client import generate_test_suite
from harness.container_env import isolated_db_environment
from harness.pytest_executor import execute_suite_against_benchmark
from sut.tests.test_human_baseline import __file__ as _human_file
import pytest


def test_isolated_db_environment_initializes_cleanly() -> None:
    with isolated_db_environment() as info:
        assert info.mode == "sqlite_isolated"
        assert info.database_url.startswith("sqlite:///")


def test_missing_api_key_raises_clear_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        generate_test_suite(
            provider="gemini",
            model_id="gemini-2.5-flash",
            strategy="zero_shot",
            prompt="test",
        )


def test_cli_end_to_end_generates_reports_charts_and_passes_gate(tmp_path: Path) -> None:
    exit_code = run_benchmark(
        provider="replay",
        runs=2,
        output_dir=tmp_path,
        enforce_gate=True,
    )
    assert exit_code == 0

    summary = json.loads((tmp_path / "eval_summary.json").read_text(encoding="utf-8"))
    cohort = json.loads((tmp_path / "cohort_comparison.json").read_text(encoding="utf-8"))
    report_md = (tmp_path / "benchmark_report.md").read_text(encoding="utf-8")

    assert summary["schemathesis_baseline"]["semantic_faults_tested"] == 16
    assert summary["schemathesis_baseline"]["semantic_faults_caught_by_schema"] == 0
    assert "friedman_oes_by_strategy" in summary["statistical_tests"]
    assert "chi2" in summary["statistical_tests"]["friedman_oes_by_strategy"]
    assert len(summary["charts"]) == 4
    assert "pareto_frontier.png" in summary["charts"]
    for chart in summary["charts"]:
        assert (tmp_path / "charts" / chart).exists()

    assert "aggregation_comparison" in summary
    assert "sensitivity_ablation" in summary
    assert "mutation_calibration" in summary
    assert "failure_taxonomy_summary" in summary
    assert "pareto_analysis" in summary

    unit_ids = {u["unit_id"] for u in cohort["units"]}
    assert "human_baseline" in unit_ids
    assert "commercial-llm-profile::combined" in unit_ids
    human_unit = next(u for u in cohort["units"] if u["unit_id"] == "human_baseline")
    assert human_unit["coverage"]["operation_coverage"] > 0.5
    assert human_unit["coverage"]["line_coverage"] > 0.5
    assert "oracle_confusion_metrics" in human_unit["metrics"]
    assert "moe_95_cl" in human_unit["metrics"]
    assert "t_apit_geom" in human_unit["metrics"]
    assert "t_apit_penalized" in human_unit["metrics"]
    assert "T-APIT_abs" in report_md
    assert "Pareto Frontier" in report_md


def test_subprocess_executor_captures_real_coverage_and_kills_faults() -> None:
    human_code = Path(_human_file).read_text(encoding="utf-8")
    res = execute_suite_against_benchmark(
        human_code,
        repetitions=1,
        fault_ids=("F01", "F04"),
        executor_mode="subprocess",
    )
    assert res.passed_clean_s0 is True
    assert res.operation_coverage > 0.5
    assert res.line_coverage > 0.5
    assert res.d_sc > 0.5
    assert set(res.killed_fault_ids) == {"F01", "F04"}


def test_inprocess_executor_handles_zero_arg_test_functions() -> None:
    code = '''
from fastapi.testclient import TestClient
from sut.app.main import create_app

def test_zero_arg_health() -> None:
    c = TestClient(create_app())
    assert c.get("/health").status_code == 200
'''
    res = execute_suite_against_benchmark(
        code, repetitions=1, fault_ids=(), executor_mode="inprocess"
    )
    assert res.passed_clean_s0 is True


def test_gemini_empty_candidates_raises_clear_runtime_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")

    class _MockResp:
        status_code = 200
        def raise_for_status(self) -> None:
            return None
        def json(self) -> dict:
            return {"candidates": []}

    monkeypatch.setattr("generators.llm_client.httpx.post", lambda *a, **kw: _MockResp())
    with pytest.raises(RuntimeError, match="no candidates"):
        generate_test_suite(
            provider="gemini",
            model_id="gemini-2.5-flash",
            strategy="zero_shot",
            prompt="test",
        )


def test_build_openapi_summary_includes_methods_fields_and_statuses() -> None:
    summary = _build_openapi_summary()
    assert "POST /orders" in summary
    assert "body={" in summary
    assert "-> [" in summary


def test_cli_end_to_end_petclinic_sut_kills_all_faults(tmp_path: Path) -> None:
    exit_code = run_benchmark(
        provider="replay",
        runs=2,
        output_dir=tmp_path,
        enforce_gate=False,
        sut_name="petclinic",
    )
    assert exit_code == 0
    summary = json.loads((tmp_path / "eval_summary.json").read_text(encoding="utf-8"))
    assert summary["sut_target"] == "petclinic"
    assert summary["best_configuration"]["metrics"]["killed_faults_count"] == 4
    assert summary["istqb_foundation"]["metamorphic_relations_check"]["skipped"] is True
