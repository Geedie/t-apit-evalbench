"""Integration test verifying Schemathesis OpenAPI 3.1 baseline execution."""

from __future__ import annotations

from harness.schemathesis_baseline import run_schemathesis_baseline


def test_schemathesis_runs_cleanly_on_sut_and_evades_semantic_faults() -> None:
    report = run_schemathesis_baseline(max_examples_per_op=2, fault_ids=("F04", "F09", "F10"))
    assert report.schema_checks_s0 > 0
    assert report.semantic_faults_tested == 3
    # Schema-valid 200/201 semantic faults must not trigger schema validation failures
    assert report.semantic_faults_caught_by_schema == 0
