"""Tests for the reusable audit-python CLI / py_suite_auditor module."""

from __future__ import annotations

import json
from pathlib import Path

from evalbench.py_suite_auditor import audit_python_suite


def test_audit_python_passes_clean_baseline_suite(tmp_path: Path) -> None:
    baseline = Path(__file__).resolve().parents[1] / "sut" / "tests" / "test_human_baseline.py"
    out_dir = tmp_path / "reports"
    exit_code = audit_python_suite(baseline, out_dir, enforce_gate=True)
    assert exit_code == 0

    report = json.loads((out_dir / "python_audit_report.json").read_text(encoding="utf-8"))
    assert report["quality_gate"]["passed"] is True
    assert report["t_apit_abs"] >= 0.75
    assert (out_dir / "python_audit_report.md").exists()


def test_audit_python_flags_smelly_suite_with_enforce_gate(tmp_path: Path) -> None:
    suite_dir = tmp_path / "bad_tests"
    suite_dir.mkdir()
    fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
    (suite_dir / "test_bad.py").write_text(
        f'''
TOKEN = "{fake_jwt}"

def test_empty():
    x = 1 + 1

def test_tautology():
    assert True
''',
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    exit_code = audit_python_suite(suite_dir, out_dir, enforce_gate=True)
    assert exit_code == 1

    report = json.loads((out_dir / "python_audit_report.json").read_text(encoding="utf-8"))
    assert report["quality_gate"]["passed"] is False
    assert report["static_summary"]["empty_tests"] == 1
    assert report["static_summary"]["tautological_oracles"] == 1
    assert report["static_summary"]["hardcoded_secrets"] == 1
