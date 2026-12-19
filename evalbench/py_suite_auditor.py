"""Reusable static quality & security auditor for external Python pytest API suites."""

from __future__ import annotations

import json
from pathlib import Path

from metrics.ast_stability import evaluate_generation_stability
from metrics.smell_security_scanner import scan_test_suite
from metrics.t_apit import TAPITUnitInput, compute_t_apit_abs, evaluate_quality_gate


def _collect_python_test_files(suite_path: Path) -> list[Path]:
    if suite_path.is_file():
        return [suite_path]
    if not suite_path.is_dir():
        raise FileNotFoundError(f"Suite path does not exist: {suite_path}")
    files = sorted(
        {
            *suite_path.rglob("test_*.py"),
            *suite_path.rglob("*_test.py"),
        }
    )
    if not files:
        raise FileNotFoundError(f"No test_*.py or *_test.py files found in {suite_path}")
    return files


def audit_python_suite(
    suite_path: Path,
    output_dir: Path,
    *,
    enforce_gate: bool = False,
) -> int:
    """Audits Python pytest API test files and emits python_audit_report.{json,md}."""
    files = _collect_python_test_files(suite_path)
    output_dir.mkdir(parents=True, exist_ok=True)

    codes: list[str] = []
    per_file: list[dict] = []
    total_tests = 0
    empty_tests = 0
    status_only_tests = 0
    tautological_oracles = 0
    assertion_roulette_tests = 0
    hardcoded_secrets = 0
    hardcoded_urls = 0
    total_loc = 0
    hygiene_scores: list[float] = []

    base_dir = suite_path.parent if suite_path.is_file() else suite_path
    for fpath in files:
        code = fpath.read_text(encoding="utf-8")
        codes.append(code)
        rep = scan_test_suite(code)
        total_tests += rep.total_tests
        empty_tests += rep.empty_tests
        status_only_tests += rep.status_only_tests
        tautological_oracles += rep.tautological_oracles
        assertion_roulette_tests += rep.assertion_roulette_tests
        hardcoded_secrets += rep.hardcoded_secrets
        hardcoded_urls += rep.hardcoded_urls
        total_loc += rep.loc
        hygiene_scores.append(rep.hygiene_score)
        per_file.append(
            {
                "file": str(fpath.relative_to(base_dir)),
                "loc": rep.loc,
                "total_tests": rep.total_tests,
                "empty_tests": rep.empty_tests,
                "status_only_tests": rep.status_only_tests,
                "tautological_oracles": rep.tautological_oracles,
                "assertion_roulette_tests": rep.assertion_roulette_tests,
                "hardcoded_secrets": rep.hardcoded_secrets,
                "hygiene_score": rep.hygiene_score,
            }
        )

    mean_sce, mean_s_jsd = (
        evaluate_generation_stability(codes) if len(codes) >= 2 else (1.0, 1.0)
    )
    mean_hygiene = sum(hygiene_scores) / max(1, len(hygiene_scores))
    trivial_tests = empty_tests + tautological_oracles + status_only_tests
    non_trivial_ratio = (
        0.0 if total_tests == 0 else max(0.0, 1.0 - (trivial_tests / total_tests))
    )

    d_ev = 1.0 if total_tests > 0 else 0.0
    d_st = round(0.4 * mean_s_jsd + 0.6 * d_ev, 4)
    d_so = round(non_trivial_ratio, 4)
    d_sc = round(non_trivial_ratio, 4)
    d_hy = round(mean_hygiene, 4)
    nfr = 1.0

    unit = TAPITUnitInput(
        unit_id=f"python-audit::{suite_path.name}",
        d_ev=d_ev,
        d_st=d_st,
        d_so=d_so,
        d_sc=d_sc,
        d_hy=d_hy,
        nfr=nfr,
        empty_tests=empty_tests,
        tautological_oracles=tautological_oracles,
        hardcoded_secrets=hardcoded_secrets,
    )
    t_abs = compute_t_apit_abs(unit)
    gate = evaluate_quality_gate(unit, t_abs)

    payload = {
        "schema_version": "1.0.0",
        "suite_path": str(suite_path),
        "files_count": len(files),
        "total_loc": total_loc,
        "structural_metrics": {
            "mean_sce": round(mean_sce, 4),
            "mean_s_jsd": round(mean_s_jsd, 4),
        },
        "static_summary": {
            "total_tests": total_tests,
            "empty_tests": empty_tests,
            "status_only_tests": status_only_tests,
            "tautological_oracles": tautological_oracles,
            "assertion_roulette_tests": assertion_roulette_tests,
            "hardcoded_secrets": hardcoded_secrets,
            "hardcoded_urls": hardcoded_urls,
            "mean_hygiene_score": round(mean_hygiene, 4),
        },
        "t_apit_abs": t_abs,
        "quality_gate": {"passed": gate.passed, "violations": gate.violations},
        "files": per_file,
    }
    (output_dir / "python_audit_report.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )

    verdict = "PASS" if gate.passed else "FAIL"
    md_lines = [
        "# Python API Test Suite Audit Report (`T-APIT` Static Gate)",
        "",
        f"- Audited files: `{len(files)}` (`{total_loc}` LOC, `{total_tests}` tests)",
        f"- Static `T-APIT_abs`: **{t_abs:.4f}** | Quality Gate: **{verdict}**",
        f"- AST Consistency: `SCE={mean_sce:.4f}`, `S_JSD={mean_s_jsd:.4f}`",
        (
            f"- Smells & Secrets: `empty={empty_tests}`, `tautologies={tautological_oracles}`, "
            f"`status_only={status_only_tests}`, `secrets={hardcoded_secrets}`"
        ),
        "",
        "| File | LOC | Tests | Empty | Tautologies | Status-Only | Secrets | Hygiene |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        *[
            (
                f"| `{f['file']}` | {f['loc']} | {f['total_tests']} | {f['empty_tests']} | "
                f"{f['tautological_oracles']} | {f['status_only_tests']} | {f['hardcoded_secrets']} | "
                f"{f['hygiene_score']:.2f} |"
            )
            for f in per_file
        ],
    ]
    if gate.violations:
        md_lines.extend(["", "## Gate Violations", *[f"- {r}" for r in gate.violations]])
    (output_dir / "python_audit_report.md").write_text(
        "\n".join(md_lines) + "\n", encoding="utf-8"
    )

    if enforce_gate and not gate.passed:
        return 1
    return 0
