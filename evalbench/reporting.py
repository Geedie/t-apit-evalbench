"""Benchmark JSON/Markdown and SARIF 2.1.0 report writers for T-APIT EvalBench."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_sarif_report(
    output_path: Path,
    *,
    tool_name: str,
    rules: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> Path:
    """Writes a SARIF 2.1.0 JSON report for GitHub Code Scanning / CI ingestion."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sarif_payload = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": tool_name,
                        "version": "1.0.0",
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
    output_path.write_text(json.dumps(sarif_payload, indent=2), encoding="utf-8")
    return output_path


def write_benchmark_reports(
    output_dir: Path,
    *,
    summary_payload: dict[str, Any],
    cohort_payload: dict[str, Any],
    sorted_units: list[dict[str, Any]],
    schemathesis_rep: Any,
    kw_stat: float,
    kw_p: float,
    fr_stat: float,
    fr_p: float,
    tau: float,
    tau_p: float,
    ent_weights: dict[str, float],
    ai_best: dict[str, Any],
    mr_check: dict[str, Any],
    total_energy_wh: float,
    total_co2_grams: float,
    runs: int,
    chart_files: list[str],
) -> None:
    """Writes eval_summary.json, cohort_comparison.json, and benchmark_report.md."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "eval_summary.json").write_text(
        json.dumps(summary_payload, indent=2), encoding="utf-8"
    )
    (output_dir / "cohort_comparison.json").write_text(
        json.dumps(cohort_payload, indent=2), encoding="utf-8"
    )

    md_lines = [
        "# T-APIT EvalBench — Benchmark Results Report",
        "",
        "## 1. Cohort Comparison (Human Baseline vs. LLM/SLM Strategies)",
        "",
        "| Unit | `T-APIT_abs` | `T-APIT_ent` | `OES` (Mean) | `P25` Tail | `OER` | `SCE` | `OC` / `LC` | `TTKT` | Quality Gate |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for u in sorted_units:
        m = u["metrics"]
        c = u["coverage"]
        g = "PASS" if u["quality_gate"]["passed"] else "FAIL"
        md_lines.append(
            f"| `{u['unit_id']}` | {m['t_apit_abs']:.4f} | {m['t_apit_ent']:.4f} | "
            f"{m['oes']:.4f} | {m['tail_risk_p25']:.4f} | {m['oer']:.4f} | {m['sce_mean']:.4f} | "
            f"{c['operation_coverage']:.2f}/{c['line_coverage']:.2f} | "
            f"{m['trusted_tests_per_1k_tokens']:.2f} | **{g}** |"
        )

    md_lines.extend(
        [
            "",
            "## 2. Schemathesis OpenAPI Baseline",
            f"- Schema checks on $S_0$: `{schemathesis_rep.schema_checks_s0}`",
            f"- Semantic `200/201` faults caught by schema fuzzing: `{schemathesis_rep.semantic_faults_caught_by_schema}/{schemathesis_rep.semantic_faults_tested}`",
            "",
            "## 3. Non-Parametric Statistical Analysis",
            f"- Kruskal–Wallis (OES by strategy): `H = {kw_stat}`, `p = {kw_p}`",
            f"- Friedman (OES paired by strategy): `chi2 = {fr_stat}`, `p = {fr_p}`",
            f"- Kendall's $\\tau$ (Coverage vs. `T-APIT_abs`): `tau = {tau}`, `p = {tau_p}`",
            f"- Shannon Entropy Weights: `{json.dumps(ent_weights)}`",
            "",
            "## 4. ISTQB® CT-AI v2.0 & CT-GenAI v1.1 Foundation Metrics",
            f"- Best AI Oracle Confusion Matrix (`{ai_best['unit_id']}`): `Precision={ai_best['metrics']['oracle_confusion_metrics']['precision']}`, `Recall={ai_best['metrics']['oracle_confusion_metrics']['recall']}`, `F1={ai_best['metrics']['oracle_confusion_metrics']['f1_score']}`",
            f"- Margin of Error (95% CL, $k={runs}$): `±{ai_best['metrics']['moe_95_cl']}`",
            f"- Metamorphic Testing: `{mr_check['passed_count']}/{mr_check['total_count']}` relations passed (`passed={mr_check['passed']}`)",
            f"- Estimated Benchmark Energy & Carbon Footprint: `{total_energy_wh} Wh` / `{total_co2_grams} gCO2`",
            "",
            "## 5. Non-Compensatory Aggregation & Sensitivity / Ablation Study",
            f"- Kendall's $\\tau$ (`T-APIT_abs` vs `T-APIT_geom`): `{summary_payload.get('aggregation_comparison', {}).get('kendall_tau_abs_vs_geom', {})}`",
            f"- Kendall's $\\tau$ (`T-APIT_abs` vs `T-APIT_penalized`): `{summary_payload.get('aggregation_comparison', {}).get('kendall_tau_abs_vs_penalized', {})}`",
            f"- Flagged Compensated Units: `{summary_payload.get('aggregation_comparison', {}).get('flagged_compensated_units', [])}`",
            f"- Monte Carlo $\\pm 10\\%$ Weight Perturbation: `{summary_payload.get('sensitivity_ablation', {}).get('monte_carlo', {})}`",
            f"- Leave-One-Dimension-Out (LODO) Ablation: `{summary_payload.get('sensitivity_ablation', {}).get('lodo_ablation', {})}`",
            "",
            "## 6. Mutation-Calibrated OES",
            *(
                [
                    f"- Skipped: `{summary_payload.get('mutation_calibration', {}).get('reason', 'n/a')}`"
                ]
                if summary_payload.get("mutation_calibration", {}).get("skipped")
                else [
                    f"- Backend: `{summary_payload.get('mutation_calibration', {}).get('backend')}` (Sample size: `{summary_payload.get('mutation_calibration', {}).get('sample_size')}`)",
                    f"- Pearson $r$ = `{summary_payload.get('mutation_calibration', {}).get('pearson_r')}`, Spearman $\\rho$ = `{summary_payload.get('mutation_calibration', {}).get('spearman_rho')}`, Kendall's $\\tau$ = `{summary_payload.get('mutation_calibration', {}).get('kendall_tau')}`, MAE = `{summary_payload.get('mutation_calibration', {}).get('mae')}`",
                ]
            ),
            "",
            "## 7. Root-Cause Failure Taxonomy (AI Runs)",
            f"- Total Failure Signals: `{summary_payload.get('failure_taxonomy_summary', {}).get('total_failure_signals', 0)}`",
            f"- Counts by Category: `{json.dumps(summary_payload.get('failure_taxonomy_summary', {}).get('counts_by_category', {}))}`",
            "",
            "## 8. Pareto Frontier (Trustworthiness vs. Cost & Latency)",
            f"- Frontier (Tokens): `{summary_payload.get('pareto_analysis', {}).get('trustworthiness_vs_tokens', {}).get('frontier_unit_ids', [])}`",
            f"- Frontier (Latency): `{summary_payload.get('pareto_analysis', {}).get('trustworthiness_vs_latency', {}).get('frontier_unit_ids', [])}`",
            "",
            "## 9. Generated Figures",
            *[f"- [`charts/{name}`](./charts/{name})" for name in chart_files],
        ]
    )
    (output_dir / "benchmark_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
