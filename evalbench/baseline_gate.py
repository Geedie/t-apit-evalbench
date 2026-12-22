"""Zero-regression baseline comparison gate for T-APIT EvalBench & Unified Governance reports."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_EPS = 1e-9


@dataclass(frozen=True)
class BaselineComparisonResult:
    passed: bool
    t_apit_baseline: float
    t_apit_current: float
    t_apit_delta: float
    oes_baseline: float | None
    oes_current: float | None
    oes_delta: float | None
    violations: list[str]
    metrics_table: list[dict[str, Any]]


def _extract_normalized_metrics(report: dict[str, Any]) -> dict[str, Any]:
    """Extracts normalized quality metrics from unified, python-audit, or benchmark-summary JSON."""
    if not isinstance(report, dict):
        raise ValueError("Report payload must be a JSON object")

    # 1. benchmark_summary.json format
    if "best_configuration" in report and isinstance(report["best_configuration"], dict):
        best = report["best_configuration"]
        metrics = best.get("metrics", {}) if isinstance(best.get("metrics"), dict) else {}
        static_scan = best.get("static_scan", {}) if isinstance(best.get("static_scan"), dict) else {}
        return {
            "report_type": "benchmark_summary",
            "t_apit_abs": float(metrics.get("t_apit_abs", 0.0)),
            "oes": float(metrics["oes"]) if "oes" in metrics and metrics["oes"] is not None else None,
            "hardcoded_secrets": int(static_scan.get("hardcoded_secrets", 0)),
            "empty_tests": int(static_scan.get("empty_tests", 0)),
            "tautological_oracles": int(static_scan.get("tautological_oracles", 0)),
            "invariants": {},
        }

    # 2. unified_governance_report.json or python_audit_report.json
    if "t_apit_abs" in report:
        static_sum = (
            report.get("static_summary", {})
            if isinstance(report.get("static_summary"), dict)
            else {}
        )
        invariants_raw = report.get("invariants", {})
        invariants = (
            {str(k): bool(v) for k, v in invariants_raw.items()}
            if isinstance(invariants_raw, dict)
            else {}
        )
        report_type = "unified_governance" if "invariants" in report else "python_audit"
        return {
            "report_type": report_type,
            "t_apit_abs": float(report.get("t_apit_abs", 0.0)),
            "oes": None,
            "hardcoded_secrets": int(static_sum.get("hardcoded_secrets", 0)),
            "empty_tests": int(static_sum.get("empty_tests", 0)),
            "tautological_oracles": int(static_sum.get("tautological_oracles", 0)),
            "invariants": invariants,
        }

    raise ValueError("Unrecognized EvalBench report schema: missing 't_apit_abs' or 'best_configuration'")


def compare_quality_reports(
    current: dict[str, Any],
    baseline: dict[str, Any],
    *,
    max_t_apit_drop: float = 0.02,
    max_oes_drop: float = 0.02,
) -> BaselineComparisonResult:
    """Enforces zero-regression policy comparing current PR report against baseline."""
    cur = _extract_normalized_metrics(current)
    base = _extract_normalized_metrics(baseline)

    t_base = round(base["t_apit_abs"], 4)
    t_cur = round(cur["t_apit_abs"], 4)
    t_delta = round(t_cur - t_base, 4)

    oes_base = round(base["oes"], 4) if base["oes"] is not None else None
    oes_cur = round(cur["oes"], 4) if cur["oes"] is not None else None
    oes_delta = (
        round(oes_cur - oes_base, 4)
        if oes_base is not None and oes_cur is not None
        else None
    )

    violations: list[str] = []
    metrics_table: list[dict[str, Any]] = [
        {
            "metric": "t_apit_abs",
            "baseline": t_base,
            "current": t_cur,
            "delta": t_delta,
            "status": "PASS",
        }
    ]

    if cur["t_apit_abs"] < base["t_apit_abs"] - max_t_apit_drop - _EPS:
        violations.append(
            f"T-APIT_abs regressed from {t_base:.4f} to {t_cur:.4f} "
            f"(delta={t_delta:+.4f}, max_allowed_drop={max_t_apit_drop:.4f})"
        )
        metrics_table[0]["status"] = "FAIL"

    if oes_base is not None and oes_cur is not None and oes_delta is not None:
        oes_ok = cur["oes"] >= base["oes"] - max_oes_drop - _EPS
        if not oes_ok:
            violations.append(
                f"OES regressed from {oes_base:.4f} to {oes_cur:.4f} "
                f"(delta={oes_delta:+.4f}, max_allowed_drop={max_oes_drop:.4f})"
            )
        metrics_table.append(
            {
                "metric": "oes",
                "baseline": oes_base,
                "current": oes_cur,
                "delta": oes_delta,
                "status": "PASS" if oes_ok else "FAIL",
            }
        )

    for key in ("hardcoded_secrets", "empty_tests", "tautological_oracles"):
        b_val = base[key]
        c_val = cur[key]
        ok = c_val <= b_val
        if not ok:
            violations.append(
                f"{key} increased from {b_val} to {c_val} (new violation introduced)"
            )
        metrics_table.append(
            {
                "metric": key,
                "baseline": b_val,
                "current": c_val,
                "delta": c_val - b_val,
                "status": "PASS" if ok else "FAIL",
            }
        )

    regressed_invariants: list[str] = []
    for inv_name, base_ok in base["invariants"].items():
        if inv_name in cur["invariants"] and base_ok and not cur["invariants"][inv_name]:
            regressed_invariants.append(inv_name)
    if regressed_invariants:
        violations.append(
            f"Invariants regressed from PASS to MISSING: {', '.join(sorted(regressed_invariants))}"
        )
        metrics_table.append(
            {
                "metric": "invariants_regressed",
                "baseline": 0,
                "current": len(regressed_invariants),
                "delta": len(regressed_invariants),
                "status": "FAIL",
            }
        )

    return BaselineComparisonResult(
        passed=len(violations) == 0,
        t_apit_baseline=t_base,
        t_apit_current=t_cur,
        t_apit_delta=t_delta,
        oes_baseline=oes_base,
        oes_current=oes_cur,
        oes_delta=oes_delta,
        violations=violations,
        metrics_table=metrics_table,
    )


def run_baseline_comparison(
    current_path: Path,
    baseline_path: Path,
    output_dir: Path | None = None,
    *,
    max_t_apit_drop: float = 0.02,
    max_oes_drop: float = 0.02,
) -> tuple[int, dict[str, Any]]:
    """Loads JSON reports, compares against baseline, and optionally writes JSON/MD reports."""
    if not current_path.exists():
        raise FileNotFoundError(f"Current report not found: {current_path}")
    if not baseline_path.exists():
        raise FileNotFoundError(f"Baseline report not found: {baseline_path}")

    current_data = json.loads(current_path.read_text(encoding="utf-8"))
    baseline_data = json.loads(baseline_path.read_text(encoding="utf-8"))

    res = compare_quality_reports(
        current_data,
        baseline_data,
        max_t_apit_drop=max_t_apit_drop,
        max_oes_drop=max_oes_drop,
    )

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "passed": res.passed,
        "current_source": str(current_path),
        "baseline_source": str(baseline_path),
        "thresholds": {
            "max_t_apit_drop": max_t_apit_drop,
            "max_oes_drop": max_oes_drop,
        },
        "t_apit_baseline": res.t_apit_baseline,
        "t_apit_current": res.t_apit_current,
        "t_apit_delta": res.t_apit_delta,
        "oes_baseline": res.oes_baseline,
        "oes_current": res.oes_current,
        "oes_delta": res.oes_delta,
        "violations": res.violations,
        "metrics_table": res.metrics_table,
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "baseline_regression_report.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        verdict = "PASS" if res.passed else "FAIL"
        table_rows = []
        for row in res.metrics_table:
            delta_str = (
                f"{row['delta']:+.4f}"
                if isinstance(row["delta"], float)
                else f"{row['delta']:+d}"
            )
            table_rows.append(
                f"| `{row['metric']}` | {row['baseline']} | {row['current']} | {delta_str} | **{row['status']}** |"
            )
        md_lines = [
            "# Zero-Regression Baseline Comparison Report",
            "",
            f"- Verdict: **{verdict}**",
            f"- Current: `{current_path}`",
            f"- Baseline: `{baseline_path}`",
            "",
            "| Metric | Baseline | Current | Delta | Status |",
            "| :--- | :---: | :---: | :---: | :---: |",
            *table_rows,
        ]
        if res.violations:
            md_lines.extend(["", "## Regressions Detected", *[f"- {v}" for v in res.violations]])
        (output_dir / "baseline_regression_report.md").write_text(
            "\n".join(md_lines) + "\n", encoding="utf-8"
        )

    return (0 if res.passed else 1), payload
