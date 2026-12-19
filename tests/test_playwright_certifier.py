"""Tests cross-project certification of Project 02 TypeScript Playwright API suite."""

from __future__ import annotations

import json
from pathlib import Path

from evalbench.ts_playwright_certifier import certify_playwright_suite


def test_certifies_project_02_playwright_suite(tmp_path: Path) -> None:
    suite_dir = (
        Path(__file__).resolve().parents[2] / "api-guard-qa-suite" / "tests"
    )
    exit_code = certify_playwright_suite(suite_dir, tmp_path)
    assert exit_code == 0

    report = json.loads(
        (tmp_path / "unified_governance_report.json").read_text(encoding="utf-8")
    )
    assert report["quality_gate"]["passed"] is True
    assert report["t_apit_abs"] >= 0.75
    assert all(report["invariants"].values())
    sec_file = next(f for f in report["files"] if "secret-hygiene" in f["file"])
    assert sec_file["test_blocks"] == 1
    assert report["static_summary"]["empty_tests"] == 0
    assert report["static_summary"]["tautological_oracles"] == 0
    assert report["static_summary"]["hardcoded_secrets"] == 0


def test_certifier_flags_empty_tautology_and_real_jwt_secret(tmp_path: Path) -> None:
    suite_dir = tmp_path / "suite"
    suite_dir.mkdir()
    fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
    (suite_dir / "bad.spec.ts").write_text(
        f'''
import {{ expect, test }} from "@playwright/test";
const tok = "{fake_jwt}";
test("empty test", async () => {{
  const x = 1 + 1;
}});
test("tautology", async () => {{
  expect(true).toBe(true);
}});
''',
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    exit_code = certify_playwright_suite(suite_dir, out_dir)
    assert exit_code == 1
    report = json.loads((out_dir / "unified_governance_report.json").read_text(encoding="utf-8"))
    assert report["static_summary"]["empty_tests"] == 1
    assert report["static_summary"]["tautological_oracles"] == 1
    assert report["static_summary"]["hardcoded_secrets"] == 1


def test_certifier_respects_failed_runtime_gates_summary(tmp_path: Path) -> None:
    suite_dir = (
        Path(__file__).resolve().parents[2] / "api-guard-qa-suite" / "tests"
    )
    gates_file = tmp_path / "qa-gates-summary.json"
    gates_file.write_text(
        json.dumps(
            {
                "all_passed": False,
                "gates": [
                    {"gate": "Gate 1", "passed": True},
                    {"gate": "Gate 2", "passed": False},
                ],
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_gates"
    exit_code = certify_playwright_suite(suite_dir, out_dir, gates_summary_path=gates_file)
    assert exit_code == 1
    report = json.loads((out_dir / "unified_governance_report.json").read_text(encoding="utf-8"))
    assert report["runtime_gates"]["all_passed"] is False
    assert report["quality_gate"]["passed"] is False


def test_certifier_ignores_comments_for_invariants_and_decouples_d_so(tmp_path: Path) -> None:
    suite_dir = tmp_path / "comment_suite"
    suite_dir.mkdir()
    (suite_dir / "status_only.spec.ts").write_text(
        '''
import { expect, test } from "@playwright/test";
// TODO: BOLA BOPLA BFLA Schema.parse traceparent no-business-rules UNKNOWN POLICY_HITL_REQUIRED POLICY_PROMPT_INJECTION_BLOCKED
test("status only check", async ({ request }) => {
  const res = await request.get("/health");
  expect(res.status()).toBe(200);
});
''',
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_comments"
    exit_code = certify_playwright_suite(suite_dir, out_dir)
    assert exit_code == 1
    report = json.loads((out_dir / "unified_governance_report.json").read_text(encoding="utf-8"))
    assert not any(report["invariants"].values())
    assert report["static_summary"]["status_only_tests"] == 1
    assert report["t_apit_abs"] < 0.75
