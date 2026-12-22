"""End-to-end CLI for T-APIT EvalBench (true per-run P25, OER, real coverage, and charts)."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from itertools import combinations
from pathlib import Path

from evalbench.baseline_gate import run_baseline_comparison
from evalbench.py_suite_auditor import audit_python_suite
from evalbench.reporting import write_benchmark_reports
from evalbench.spec_drift import check_sut_drift
from evalbench.ts_playwright_certifier import certify_playwright_suite
from generators.runner import ExtractedSuite, generate_and_extract
from harness.pytest_executor import execute_suite_against_benchmark
from harness.schemathesis_baseline import run_schemathesis_baseline
from metrics.ast_stability import evaluate_generation_stability
from metrics.deepeval_adapter import check_deepeval_available, evaluate_semantic_oracle_alignment
from metrics.failure_taxonomy import (
    aggregate_cohort_taxonomy,
    aggregate_unit_taxonomy,
    classify_run_failures,
)
from metrics.istqb_ai_metrics import (
    compute_margin_of_error,
    compute_oracle_confusion_metrics,
    estimate_energy_and_co2,
    run_metamorphic_relations_check,
)
from metrics.mutation_calibration import (
    calibrate_oes_with_mutation,
    evaluate_suite_mutation_score,
    generate_service_mutants,
)
from metrics.oracle_analyzer import compute_oes
from metrics.smell_security_scanner import scan_test_suite
from metrics.t_apit import (
    TAPITUnitInput,
    compare_aggregation_models,
    compute_cohort_t_apit_ent,
    compute_t_apit_abs,
    compute_t_apit_geom,
    compute_t_apit_penalized,
    evaluate_quality_gate,
    run_sensitivity_and_ablation_study,
)
from stats.hypothesis_tests import (
    compute_pareto_frontier,
    compute_tail_and_cost_metrics,
    run_friedman,
    run_kendall_tau,
    run_kruskal_wallis,
)
from stats.visualizer import generate_charts
from sut.app.main import create_app
from sut.registry import get_sut_target


def _build_openapi_summary(app=None) -> str:
    target_app = app or create_app()
    spec = target_app.openapi()
    schemas = spec.get("components", {}).get("schemas", {})
    lines = [f"Title: {spec.get('info', {}).get('title', 'API')}"]
    for path, methods in spec.get("paths", {}).items():
        if not isinstance(methods, dict):
            continue
        for method, op in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"} or not isinstance(op, dict):
                continue
            statuses = ",".join(sorted(str(k) for k in op.get("responses", {}).keys()))
            req_fields = ""
            content = op.get("requestBody", {}).get("content", {}).get("application/json", {})
            schema = content.get("schema", {})
            ref = schema.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                schema = schemas.get(ref.rsplit("/", 1)[-1], {})
            props = schema.get("properties", {})
            if isinstance(props, dict) and props:
                req_fields = " | body={" + ", ".join(
                    f"{k}:{v.get('type', 'any') if isinstance(v, dict) else 'any'}"
                    for k, v in props.items()
                ) + "}"
            lines.append(f"- {method.upper()} {path}{req_fields} -> [{statuses}]")
    return "\n".join(lines)


def _compute_oer(codes: list[str]) -> float:
    """Output Equivalence Rate: fraction of identical normalized code pairs across k runs."""
    if len(codes) < 2:
        return 1.0
    norm = [c.strip() for c in codes]
    pairs = list(combinations(norm, 2))
    eq = sum(1 for a, b in pairs if a == b)
    return round(eq / len(pairs), 4)


def _default_models_for_provider(provider: str) -> list[str]:
    defaults = {
        "replay": ["commercial-llm-profile", "quantized-slm-q4-profile"],
        "openai": ["gpt-4.1-mini"],
        "gemini": ["gemini-2.5-flash"],
        "ollama": ["qwen2.5-coder:7b"],
    }
    return defaults.get(provider, ["commercial-llm-profile"])


def run_benchmark(
    *,
    provider: str,
    runs: int,
    output_dir: Path,
    enforce_gate: bool = False,
    models: list[str] | None = None,
    executor_mode: str | None = None,
    strategies: list[str] | None = None,
    temperature: float = 0.0,
    nfr_repetitions: int | None = None,
    sut_name: str = "order_inventory",
    timeout_seconds: int = 60,
    save_suites_dir: Path | None = None,
    replay_from_dir: Path | None = None,
    calibrate_mutation: bool = True,
) -> int:
    if runs < 1:
        raise ValueError("runs must be >= 1")
    all_strategies = ["zero_shot", "few_shot", "chain_of_code", "combined"]
    selected_strategies = strategies if strategies else all_strategies
    invalid_strats = [s for s in selected_strategies if s not in all_strategies]
    if invalid_strats:
        raise ValueError(f"Unsupported strategies: {invalid_strats}")

    sut_target = get_sut_target(sut_name)
    fault_ids = sut_target.fault_ids
    resolved_executor = (
        executor_mode
        if executor_mode is not None
        else ("inprocess" if provider == "replay" else "subprocess")
    )
    resolved_nfr_reps = max(1, nfr_repetitions if nfr_repetitions is not None else runs)

    output_dir.mkdir(parents=True, exist_ok=True)
    app_for_spec = sut_target.create_app_fn(None)
    openapi_summary = _build_openapi_summary(app_for_spec)
    valid_paths = set(app_for_spec.openapi().get("paths", {}).keys())

    model_ids = models if models else _default_models_for_provider(provider)
    strategies = selected_strategies

    cohort_units: list[TAPITUnitInput] = []
    unit_details: dict[str, dict] = {}
    representative_codes: dict[str, str] = {}
    strategy_oes_groups: dict[str, list[float]] = {s: [] for s in strategies}

    # 1. Human Baseline evaluation
    human_path = sut_target.baseline_test_path
    human_code = human_path.read_text(encoding="utf-8")
    human_scan = scan_test_suite(human_code)
    human_exec = execute_suite_against_benchmark(
        human_code,
        repetitions=runs,
        fault_ids=fault_ids,
        executor_mode=resolved_executor,
        sut_name=sut_name,
        timeout_seconds=timeout_seconds,
    )
    human_trivial = (
        human_scan.empty_tests + human_scan.tautological_oracles + human_scan.status_only_tests
    )
    human_oes = compute_oes(
        passed_clean_s0=human_exec.passed_clean_s0,
        killed_fault_ids=human_exec.killed_fault_ids,
        total_faults=len(fault_ids),
        trivial_oracle_ratio=human_trivial / max(1, human_scan.total_tests),
    )
    human_unit = TAPITUnitInput(
        unit_id="human_baseline",
        d_ev=human_exec.raw_pass_rate_s0,
        d_st=round(0.4 * 1.0 + 0.6 * human_exec.nfr, 4),
        d_so=human_oes.oes,
        d_sc=human_exec.d_sc,
        d_hy=human_scan.hygiene_score,
        nfr=human_exec.nfr,
        empty_tests=human_scan.empty_tests,
        tautological_oracles=human_scan.tautological_oracles,
        hardcoded_secrets=human_scan.hardcoded_secrets,
    )
    cohort_units.append(human_unit)
    representative_codes["human_baseline"] = human_code
    human_abs = compute_t_apit_abs(human_unit)
    human_geom = compute_t_apit_geom(human_unit)
    human_pen = compute_t_apit_penalized(human_unit)
    human_gate = evaluate_quality_gate(human_unit, human_abs)
    human_tax = aggregate_unit_taxonomy(
        [
            classify_run_failures(
                code=human_code,
                csr=1.0,
                passed_clean_s0=human_exec.passed_clean_s0,
                s0_error_types=human_exec.s0_error_types,
                killed_fault_ids=human_exec.killed_fault_ids,
                target_fault_ids=fault_ids,
                status_only_tests=human_scan.status_only_tests,
                empty_tests=human_scan.empty_tests,
                tautological_oracles=human_scan.tautological_oracles,
                valid_paths=valid_paths,
            )
        ]
    )
    unit_details["human_baseline"] = {
        "unit_id": "human_baseline",
        "model_id": "human_engineer",
        "prompt_strategy": "human_written",
        "temperature": 0.0,
        "repetitions_k": runs,
        "total_tokens": 0,
        "avg_tokens_per_run": 0.0,
        "mean_latency_ms": 0.0,
        "estimated_cost_usd": 0.0,
        "funnel": {"msr": 1.0, "csr": 1.0, "raw_pass_rate_s0": human_exec.raw_pass_rate_s0},
        "coverage": {
            "operation_coverage": human_exec.operation_coverage,
            "oc_2xx": human_exec.oc_2xx,
            "oc_4xx": human_exec.oc_4xx,
            "line_coverage": human_exec.line_coverage,
            "branch_coverage": human_exec.branch_coverage,
        },
        "dimensions_absolute": human_unit.as_dict(),
        "metrics": {
            "t_apit_abs": human_abs,
            "t_apit_geom": human_geom,
            "t_apit_penalized": human_pen,
            "compensation_gap": round(human_abs - human_geom, 4),
            "oes": human_oes.oes,
            "oes_median": human_oes.oes,
            "killed_faults_count": human_oes.killed_faults,
            "killed_fault_ids": human_exec.killed_fault_ids,
            "sce_mean": 1.0,
            "s_jsd_mean": 1.0,
            "oer": 1.0,
            "nfr": human_exec.nfr,
            "tail_risk_p25": human_oes.oes,
            "sub_50_failure_rate": 0.0,
            "bootstrap_ci_95": [human_oes.oes, human_oes.oes],
            "trusted_tests_per_1k_tokens": 0.0,
            "oracle_alignment": evaluate_semantic_oracle_alignment(
                human_code, spec_rules=list(sut_target.domain_rule_tokens)
            ).alignment_score,
            "moe_95_cl": 0.0,
            "energy_wh": 0.0,
            "co2_grams": 0.0,
            "oracle_confusion_metrics": compute_oracle_confusion_metrics(
                tp=human_oes.killed_faults,
                fp=0 if human_exec.passed_clean_s0 else 1,
                fn=max(0, len(fault_ids) - human_oes.killed_faults),
                tn=1 if human_exec.passed_clean_s0 else 0,
            ),
        },
        "static_scan": {
            "total_tests": human_scan.total_tests,
            "empty_tests": human_scan.empty_tests,
            "status_only_tests": human_scan.status_only_tests,
            "tautological_oracles": human_scan.tautological_oracles,
            "hardcoded_secrets": human_scan.hardcoded_secrets,
            "smell_density_per_100_loc": human_scan.smell_density_per_100_loc,
        },
        "quality_gate": {"passed": human_gate.passed, "violations": human_gate.violations},
        "failure_taxonomy": human_tax,
    }

    # 2. Evaluate EVERY individual run (0..runs-1) per (model, strategy) for true P25 & OER
    for model_id in model_ids:
        for strategy in strategies:
            unit_id = f"{model_id}::{strategy}"
            extracted_runs: list[ExtractedSuite] = []
            safe_model = model_id.replace(":", "_").replace("/", "_")
            for i in range(runs):
                if replay_from_dir is not None:
                    snap_path = replay_from_dir / safe_model / strategy / f"run_{i}.py"
                    if not snap_path.exists():
                        raise FileNotFoundError(f"Replay snapshot not found: {snap_path}")
                    snap_code = snap_path.read_text(encoding="utf-8")
                    try:
                        compile(snap_code, str(snap_path), "exec")
                        snap_csr = 1.0 if snap_code.strip() else 0.0
                    except SyntaxError:
                        snap_csr = 0.0
                    ext = ExtractedSuite(
                        raw_text=snap_code,
                        extracted_code=snap_code,
                        msr=1.0,
                        csr=snap_csr,
                        total_tokens=0,
                        estimated_cost_usd=0.0,
                    )
                else:
                    ext = generate_and_extract(
                        provider=provider,
                        model_id=model_id,
                        strategy=strategy,
                        openapi_summary=openapi_summary,
                        run_index=i,
                        temperature=temperature,
                        sut_name=sut_name,
                    )
                if save_suites_dir is not None:
                    dest = save_suites_dir / safe_model / strategy / f"run_{i}.py"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(ext.extracted_code, encoding="utf-8")
                extracted_runs.append(ext)
            codes = [r.extracted_code for r in extracted_runs]
            mean_sce, mean_s_jsd = evaluate_generation_stability(codes, depth=3)
            oer = _compute_oer(codes)

            per_run_oes: list[float] = []
            per_run_exec = []
            per_run_scans = []
            per_run_tax: list[dict] = []
            for r_ext, code in zip(extracted_runs, codes, strict=True):
                scan_i = scan_test_suite(code)
                exec_i = execute_suite_against_benchmark(
                    code,
                    repetitions=resolved_nfr_reps,
                    fault_ids=fault_ids,
                    executor_mode=resolved_executor,
                    sut_name=sut_name,
                    timeout_seconds=timeout_seconds,
                )
                trivial_i = scan_i.empty_tests + scan_i.tautological_oracles + scan_i.status_only_tests
                oes_i = compute_oes(
                    passed_clean_s0=exec_i.passed_clean_s0,
                    killed_fault_ids=exec_i.killed_fault_ids,
                    total_faults=len(fault_ids),
                    trivial_oracle_ratio=trivial_i / max(1, scan_i.total_tests),
                )
                per_run_oes.append(oes_i.oes)
                per_run_exec.append(exec_i)
                per_run_scans.append(scan_i)
                per_run_tax.append(
                    classify_run_failures(
                        code=code,
                        csr=r_ext.csr,
                        passed_clean_s0=exec_i.passed_clean_s0,
                        s0_error_types=exec_i.s0_error_types,
                        killed_fault_ids=exec_i.killed_fault_ids,
                        target_fault_ids=fault_ids,
                        status_only_tests=scan_i.status_only_tests,
                        empty_tests=scan_i.empty_tests,
                        tautological_oracles=scan_i.tautological_oracles,
                        valid_paths=valid_paths,
                    )
                )

            strategy_oes_groups[strategy].extend(per_run_oes)

            mean_raw_pass = statistics.fmean(e.raw_pass_rate_s0 for e in per_run_exec)
            mean_csr = statistics.fmean(r.csr for r in extracted_runs)
            mean_msr = statistics.fmean(r.msr for r in extracted_runs)
            mean_nfr = statistics.fmean(e.nfr for e in per_run_exec)
            mean_oes = statistics.fmean(per_run_oes)
            mean_d_sc = statistics.fmean(e.d_sc for e in per_run_exec)
            mean_hy = statistics.fmean(s.hygiene_score for s in per_run_scans)

            d_ev = round(mean_raw_pass * mean_csr, 4)
            d_st = round(0.4 * (mean_s_jsd * mean_csr) + 0.6 * mean_nfr, 4)
            d_so = round(mean_oes, 4)
            d_sc = round(mean_d_sc, 4)
            d_hy = round(mean_hy, 4)

            max_empty = max(s.empty_tests for s in per_run_scans)
            max_status_only = max(s.status_only_tests for s in per_run_scans)
            max_taut = max(s.tautological_oracles for s in per_run_scans)
            max_sec = max(s.hardcoded_secrets for s in per_run_scans)
            mean_smell_density = round(
                statistics.fmean(s.smell_density_per_100_loc for s in per_run_scans), 3
            )
            union_killed = sorted({fid for e in per_run_exec for fid in e.killed_fault_ids})
            mean_killed_per_run = round(
                statistics.fmean(len(e.killed_fault_ids) for e in per_run_exec), 2
            )
            mean_oracle_align = round(
                statistics.fmean(
                    evaluate_semantic_oracle_alignment(
                        c, spec_rules=list(sut_target.domain_rule_tokens)
                    ).alignment_score
                    for c in codes
                ),
                4,
            )

            agg_tp = sum(len(e.killed_fault_ids) for e in per_run_exec)
            agg_fp = sum(0 if e.passed_clean_s0 else 1 for e in per_run_exec)
            agg_fn = sum(max(0, len(fault_ids) - len(e.killed_fault_ids)) for e in per_run_exec)
            agg_tn = sum(1 if e.passed_clean_s0 else 0 for e in per_run_exec)

            unit = TAPITUnitInput(
                unit_id=unit_id,
                d_ev=d_ev,
                d_st=d_st,
                d_so=d_so,
                d_sc=d_sc,
                d_hy=d_hy,
                nfr=round(mean_nfr, 4),
                empty_tests=max_empty,
                tautological_oracles=max_taut,
                hardcoded_secrets=max_sec,
            )
            cohort_units.append(unit)
            representative_codes[unit_id] = codes[0]
            t_abs = compute_t_apit_abs(unit)
            t_geom = compute_t_apit_geom(unit)
            t_pen = compute_t_apit_penalized(unit)
            gate = evaluate_quality_gate(unit, t_abs)

            total_tokens = sum(r.total_tokens for r in extracted_runs)
            avg_tokens = round(total_tokens / max(1, runs), 2)
            mean_latency = round(
                statistics.fmean(r.generation_latency_ms for r in extracted_runs), 2
            )
            total_cost = round(sum(r.estimated_cost_usd for r in extracted_runs), 6)
            trusted_tests = sum(
                s.total_tests
                for s, o, e in zip(per_run_scans, per_run_oes, per_run_exec, strict=True)
                if o >= 0.80 and e.nfr >= 0.99
            )

            tail_cost = compute_tail_and_cost_metrics(
                per_run_oes,
                trusted_test_count=trusted_tests,
                total_tokens=total_tokens,
            )
            moe_stats = compute_margin_of_error(per_run_oes)
            energy_stats = estimate_energy_and_co2(total_tokens)
            rep_scan = per_run_scans[0]

            unit_details[unit_id] = {
                "unit_id": unit_id,
                "model_id": model_id,
                "prompt_strategy": strategy,
                "temperature": temperature,
                "repetitions_k": runs,
                "total_tokens": total_tokens,
                "avg_tokens_per_run": avg_tokens,
                "mean_latency_ms": mean_latency,
                "estimated_cost_usd": total_cost,
                "per_run_oes": per_run_oes,
                "funnel": {
                    "msr": round(mean_msr, 4),
                    "csr": round(mean_csr, 4),
                    "raw_pass_rate_s0": round(mean_raw_pass, 4),
                },
                "coverage": {
                    "operation_coverage": round(statistics.fmean(e.operation_coverage for e in per_run_exec), 4),
                    "oc_2xx": round(statistics.fmean(e.oc_2xx for e in per_run_exec), 4),
                    "oc_4xx": round(statistics.fmean(e.oc_4xx for e in per_run_exec), 4),
                    "line_coverage": round(statistics.fmean(e.line_coverage for e in per_run_exec), 4),
                    "branch_coverage": round(statistics.fmean(e.branch_coverage for e in per_run_exec), 4),
                },
                "dimensions_absolute": unit.as_dict(),
                "metrics": {
                    "t_apit_abs": t_abs,
                    "t_apit_geom": t_geom,
                    "t_apit_penalized": t_pen,
                    "compensation_gap": round(t_abs - t_geom, 4),
                    "oes": round(mean_oes, 4),
                    "oes_median": tail_cost.median,
                    "killed_faults_count": len(union_killed),
                    "mean_killed_faults_per_run": mean_killed_per_run,
                    "killed_fault_ids": union_killed,
                    "sce_mean": round(mean_sce, 4),
                    "s_jsd_mean": round(mean_s_jsd, 4),
                    "oer": oer,
                    "nfr": round(mean_nfr, 4),
                    "tail_risk_p25": tail_cost.p25,
                    "sub_50_failure_rate": tail_cost.sub_50_failure_rate,
                    "bootstrap_ci_95": list(tail_cost.bootstrap_ci_95),
                    "trusted_tests_per_1k_tokens": tail_cost.trusted_tests_per_1k_tokens,
                    "oracle_alignment": mean_oracle_align,
                    "moe_95_cl": moe_stats["moe_95_cl"],
                    "energy_wh": energy_stats["energy_wh"],
                    "co2_grams": energy_stats["co2_grams"],
                    "oracle_confusion_metrics": compute_oracle_confusion_metrics(
                        tp=agg_tp,
                        fp=agg_fp,
                        fn=agg_fn,
                        tn=agg_tn,
                    ),
                },
                "static_scan": {
                    "total_tests": rep_scan.total_tests,
                    "empty_tests": max_empty,
                    "status_only_tests": max_status_only,
                    "tautological_oracles": max_taut,
                    "hardcoded_secrets": max_sec,
                    "smell_density_per_100_loc": mean_smell_density,
                },
                "quality_gate": {"passed": gate.passed, "violations": gate.violations},
                "failure_taxonomy": aggregate_unit_taxonomy(per_run_tax),
            }

    ent_scores, ent_weights = compute_cohort_t_apit_ent(cohort_units)
    for uid, ent_val in ent_scores.items():
        unit_details[uid]["metrics"]["t_apit_ent"] = ent_val

    schemathesis_rep = run_schemathesis_baseline(
        max_examples_per_op=2, fault_ids=fault_ids, sut_name=sut_name
    )
    if sut_name == "order_inventory":
        mr_check = run_metamorphic_relations_check()
    else:
        mr_check = {"passed": True, "skipped": True, "passed_count": 0, "total_count": 0}

    kw_stat, kw_p = (
        run_kruskal_wallis([strategy_oes_groups[s] for s in strategies])
        if len(strategies) >= 2
        else (0.0, 1.0)
    )
    fr_stat, fr_p = (
        run_friedman([strategy_oes_groups[s] for s in strategies])
        if len(strategies) >= 3
        else (0.0, 1.0)
    )
    cov_list = [u.d_sc for u in cohort_units]
    tapit_list = [unit_details[u.unit_id]["metrics"]["t_apit_abs"] for u in cohort_units]
    tau, tau_p = run_kendall_tau(cov_list, tapit_list)

    sorted_units = sorted(
        unit_details.values(), key=lambda x: x["metrics"]["t_apit_abs"], reverse=True
    )

    aggregation_comparison = compare_aggregation_models(cohort_units)
    sensitivity_ablation = run_sensitivity_and_ablation_study(cohort_units)
    failure_taxonomy_summary = aggregate_cohort_taxonomy(
        {uid: d["failure_taxonomy"] for uid, d in unit_details.items() if uid != "human_baseline"}
    )
    ai_points = [
        {
            "unit_id": uid,
            "t_apit_abs": d["metrics"]["t_apit_abs"],
            "avg_tokens_per_run": d["avg_tokens_per_run"],
            "mean_latency_ms": d["mean_latency_ms"],
        }
        for uid, d in unit_details.items()
        if uid != "human_baseline"
    ]
    pareto_analysis = {
        "trustworthiness_vs_tokens": compute_pareto_frontier(
            ai_points, x_key="avg_tokens_per_run", y_key="t_apit_abs"
        ),
        "trustworthiness_vs_latency": compute_pareto_frontier(
            ai_points, x_key="mean_latency_ms", y_key="t_apit_abs"
        ),
    }

    if calibrate_mutation and sut_name == "order_inventory":
        mutants = generate_service_mutants(max_mutants=12)
        calib_pairs: list[tuple[str, float, float]] = []
        for uid, d in unit_details.items():
            rep_code = representative_codes.get(uid, "")
            mut_res = evaluate_suite_mutation_score(
                rep_code, mutants=mutants, sut_name=sut_name
            )
            calib_pairs.append((uid, d["metrics"]["oes"], mut_res.mutation_score))
        mutation_calibration = calibrate_oes_with_mutation(calib_pairs)
    else:
        mutation_calibration = {
            "skipped": True,
            "reason": "Disabled or non-order_inventory SUT",
        }

    chart_files = generate_charts(
        sorted_units, ent_weights, output_dir / "charts", pareto_analysis=pareto_analysis
    )

    ai_best = max(
        (v for k, v in unit_details.items() if k != "human_baseline"),
        key=lambda item: item["metrics"]["t_apit_abs"],
    )
    total_energy_wh = round(
        sum(v["metrics"].get("energy_wh", 0.0) for k, v in unit_details.items() if k != "human_baseline"),
        4,
    )
    total_co2_grams = round(
        sum(v["metrics"].get("co2_grams", 0.0) for k, v in unit_details.items() if k != "human_baseline"),
        4,
    )
    summary_payload = {
        "schema_version": "1.0.0",
        "sut_target": sut_name,
        "deepeval_status": check_deepeval_available().detail,
        "best_configuration": ai_best,
        "istqb_foundation": {
            "metamorphic_relations_check": mr_check,
            "best_oracle_confusion_metrics": ai_best["metrics"]["oracle_confusion_metrics"],
            "best_moe_95_cl": ai_best["metrics"]["moe_95_cl"],
            "total_energy_wh": total_energy_wh,
            "total_co2_grams": total_co2_grams,
        },
        "charts": chart_files,
        "schemathesis_baseline": {
            "schema_checks_s0": schemathesis_rep.schema_checks_s0,
            "s0_failures": schemathesis_rep.s0_failures,
            "semantic_faults_tested": schemathesis_rep.semantic_faults_tested,
            "semantic_faults_caught_by_schema": schemathesis_rep.semantic_faults_caught_by_schema,
            "caught_fault_ids": schemathesis_rep.caught_fault_ids,
        },
        "statistical_tests": {
            "kruskal_wallis_oes_by_strategy": {"H": kw_stat, "p_value": kw_p},
            "friedman_oes_by_strategy": {"chi2": fr_stat, "p_value": fr_p},
            "kendall_tau_coverage_vs_t_apit": {"tau": tau, "p_value": tau_p},
            "shannon_entropy_weights": ent_weights,
        },
        "aggregation_comparison": aggregation_comparison,
        "sensitivity_ablation": sensitivity_ablation,
        "mutation_calibration": mutation_calibration,
        "failure_taxonomy_summary": failure_taxonomy_summary,
        "pareto_analysis": pareto_analysis,
    }
    cohort_payload = {
        "schema_version": "1.0.0",
        "sut_target": sut_name,
        "entropy_weights": ent_weights,
        "units": sorted_units,
    }

    write_benchmark_reports(
        output_dir,
        summary_payload=summary_payload,
        cohort_payload=cohort_payload,
        sorted_units=sorted_units,
        schemathesis_rep=schemathesis_rep,
        kw_stat=kw_stat,
        kw_p=kw_p,
        fr_stat=fr_stat,
        fr_p=fr_p,
        tau=tau,
        tau_p=tau_p,
        ent_weights=ent_weights,
        ai_best=ai_best,
        mr_check=mr_check,
        total_energy_wh=total_energy_wh,
        total_co2_grams=total_co2_grams,
        runs=runs,
        chart_files=chart_files,
    )

    if enforce_gate and (not ai_best["quality_gate"]["passed"] or not mr_check["passed"]):
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="T-APIT EvalBench CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run full T-APIT benchmark")
    run_p.add_argument(
        "--provider", default="replay", choices=["replay", "ollama", "openai", "gemini"]
    )
    run_p.add_argument("--runs", type=int, default=5)
    run_p.add_argument("--output", type=Path, default=Path("reports"))
    run_p.add_argument("--enforce-gate", action="store_true")
    run_p.add_argument("--models", nargs="+", default=None)
    run_p.add_argument(
        "--executor-mode", default=None, choices=["inprocess", "subprocess"]
    )
    run_p.add_argument("--strategies", nargs="+", default=None)
    run_p.add_argument("--temperature", type=float, default=0.0)
    run_p.add_argument("--nfr-repetitions", type=int, default=None)
    run_p.add_argument(
        "--sut", default="order_inventory", choices=["order_inventory", "petclinic"]
    )
    run_p.add_argument("--timeout", type=int, default=60)
    run_p.add_argument("--save-suites", type=Path, default=None)
    run_p.add_argument("--replay-from", type=Path, default=None)
    run_p.add_argument("--no-calibrate-mutation", action="store_true")

    cert_p = sub.add_parser("certify-playwright", help="Certify TypeScript Playwright suite")
    cert_p.add_argument("--suite-dir", type=Path, required=True)
    cert_p.add_argument("--gates-summary", type=Path, default=None)
    cert_p.add_argument("--invariants-config", type=Path, default=None)
    cert_p.add_argument("--output", type=Path, default=Path("reports"))
    cert_p.add_argument("--sarif", action="store_true")
    cert_p.add_argument("--changed-files", nargs="+", type=Path, default=None)

    audit_p = sub.add_parser("audit-python", help="Audit an external Python pytest API suite")
    audit_p.add_argument("--suite-dir", type=Path, required=True)
    audit_p.add_argument("--output", type=Path, default=Path("reports"))
    audit_p.add_argument("--enforce-gate", action="store_true")
    audit_p.add_argument("--sarif", action="store_true")
    audit_p.add_argument("--execute", action="store_true")
    audit_p.add_argument("--changed-files", nargs="+", type=Path, default=None)

    cmp_p = sub.add_parser(
        "compare-baseline",
        help="Enforce zero-regression gate comparing current report against baseline",
    )
    cmp_p.add_argument("--current", type=Path, required=True)
    cmp_p.add_argument("--baseline", type=Path, required=True)
    cmp_p.add_argument("--max-drop", type=float, default=0.02)
    cmp_p.add_argument("--max-oes-drop", type=float, default=0.02)
    cmp_p.add_argument("--output", type=Path, default=None)
    cmp_p.add_argument("--json", action="store_true")

    drift_p = sub.add_parser("check-drift", help="Detect OpenAPI spec-vs-test drift")
    drift_p.add_argument(
        "--sut", default="order_inventory", choices=["order_inventory", "petclinic"]
    )
    drift_p.add_argument("--baseline", type=Path, default=None)
    drift_p.add_argument("--suite-dir", type=Path, default=None)
    drift_p.add_argument("--output", type=Path, default=None)
    drift_p.add_argument("--update-baseline", action="store_true")
    drift_p.add_argument("--enforce-gate", action="store_true")

    cal_p = sub.add_parser("calibrate-oes", help="Calibrate OES against AST service mutants")
    cal_p.add_argument("--max-mutants", type=int, default=12)
    cal_p.add_argument("--output", type=Path, default=Path("reports"))

    args = parser.parse_args()
    if args.command == "run":
        sys.exit(
            run_benchmark(
                provider=args.provider,
                runs=args.runs,
                output_dir=args.output,
                enforce_gate=args.enforce_gate,
                models=args.models,
                executor_mode=args.executor_mode,
                strategies=args.strategies,
                temperature=args.temperature,
                nfr_repetitions=args.nfr_repetitions,
                sut_name=args.sut,
                timeout_seconds=args.timeout,
                save_suites_dir=args.save_suites,
                replay_from_dir=args.replay_from,
                calibrate_mutation=not args.no_calibrate_mutation,
            )
        )
    if args.command == "certify-playwright":
        sys.exit(
            certify_playwright_suite(
                args.suite_dir,
                args.output,
                gates_summary_path=args.gates_summary,
                invariants_config_path=args.invariants_config,
                emit_sarif=args.sarif,
                changed_files=args.changed_files,
            )
        )
    if args.command == "audit-python":
        sys.exit(
            audit_python_suite(
                args.suite_dir,
                args.output,
                enforce_gate=args.enforce_gate,
                emit_sarif=args.sarif,
                execute=args.execute,
                changed_files=args.changed_files,
            )
        )
    if args.command == "compare-baseline":
        code, report = run_baseline_comparison(
            args.current,
            args.baseline,
            output_dir=args.output,
            max_t_apit_drop=args.max_drop,
            max_oes_drop=args.max_oes_drop,
        )
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            verdict = "PASS" if report["passed"] else "FAIL"
            print(
                f"Baseline Regression Gate: {verdict} "
                f"(T-APIT {report['t_apit_baseline']:.4f} -> {report['t_apit_current']:.4f}, "
                f"delta={report['t_apit_delta']:+.4f})"
            )
            for v in report["violations"]:
                print(f"  - {v}", file=sys.stderr)
        sys.exit(code)
    if args.command == "check-drift":
        code, report = check_sut_drift(
            args.sut,
            baseline_path=args.baseline,
            suite_dir=args.suite_dir,
            output_dir=args.output,
            update_baseline=args.update_baseline,
            enforce_gate=args.enforce_gate,
        )
        print(json.dumps(report, indent=2))
        sys.exit(code)
    if args.command == "calibrate-oes":
        sut_target = get_sut_target("order_inventory")
        mutants = generate_service_mutants(max_mutants=args.max_mutants)
        suites: list[tuple[str, str]] = [
            ("human_baseline", sut_target.baseline_test_path.read_text(encoding="utf-8")),
        ]
        for model_id in ("commercial-llm-profile", "quantized-slm-q4-profile"):
            for strat in ("zero_shot", "few_shot", "chain_of_code", "combined"):
                ext = generate_and_extract(
                    provider="replay",
                    model_id=model_id,
                    strategy=strat,
                    openapi_summary="",
                    run_index=0,
                    sut_name="order_inventory",
                )
                suites.append((f"{model_id}::{strat}", ext.extracted_code))
        pairs: list[tuple[str, float, float]] = []
        for uid, code in suites:
            ex = execute_suite_against_benchmark(
                code, repetitions=1, fault_ids=sut_target.fault_ids, sut_name="order_inventory"
            )
            sc = scan_test_suite(code)
            triv = sc.empty_tests + sc.tautological_oracles + sc.status_only_tests
            oes_res = compute_oes(
                passed_clean_s0=ex.passed_clean_s0,
                killed_fault_ids=ex.killed_fault_ids,
                total_faults=len(sut_target.fault_ids),
                trivial_oracle_ratio=triv / max(1, sc.total_tests),
            )
            mut_res = evaluate_suite_mutation_score(code, mutants=mutants, sut_name="order_inventory")
            pairs.append((uid, oes_res.oes, mut_res.mutation_score))
        calib_report = calibrate_oes_with_mutation(pairs)
        args.output.mkdir(parents=True, exist_ok=True)
        out_path = args.output / "oes_mutation_calibration.json"
        out_path.write_text(json.dumps(calib_report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(calib_report, indent=2))
        sys.exit(0)


if __name__ == "__main__":
    main()
