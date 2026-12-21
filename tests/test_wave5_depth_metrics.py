"""Unit tests for Wave 5 research depth: non-compensatory T-APIT, sensitivity/ablation,
failure taxonomy, AST mutation calibration, and Pareto frontier analysis."""

from __future__ import annotations

import ast
import math
from pathlib import Path

from metrics.failure_taxonomy import (
    aggregate_cohort_taxonomy,
    aggregate_unit_taxonomy,
    classify_run_failures,
    extract_called_endpoints,
    find_hallucinated_endpoints,
)
from metrics.mutation_calibration import (
    calibrate_oes_with_mutation,
    check_mutmut_available,
    evaluate_suite_mutation_score,
    generate_service_mutants,
)
from metrics.t_apit import (
    DIMENSIONS,
    TAPITUnitInput,
    compare_aggregation_models,
    compute_t_apit_abs,
    compute_t_apit_geom,
    compute_t_apit_penalized,
    run_sensitivity_and_ablation_study,
)
from stats.hypothesis_tests import compute_pareto_frontier


def _sample_units() -> list[TAPITUnitInput]:
    return [
        TAPITUnitInput("balanced_strong", 0.95, 0.95, 0.95, 0.90, 0.95, 1.0, 0, 0, 0),
        TAPITUnitInput("compensated_gamer", 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 0, 0, 0),
        TAPITUnitInput("balanced_mid", 0.70, 0.70, 0.70, 0.65, 0.75, 1.0, 0, 0, 0),
        TAPITUnitInput("weak_all", 0.30, 0.40, 0.20, 0.25, 0.35, 0.8, 1, 0, 0),
    ]


def test_non_compensatory_aggregation_penalizes_zero_dimension() -> None:
    gamer = TAPITUnitInput("gamer", 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 0, 0, 0)
    s_abs = compute_t_apit_abs(gamer)
    s_geom = compute_t_apit_geom(gamer)
    s_pen = compute_t_apit_penalized(gamer)

    assert math.isclose(s_abs, 0.70, abs_tol=1e-4)
    assert s_geom == 0.0
    assert s_pen < s_abs

    comp = compare_aggregation_models(_sample_units())
    assert "compensated_gamer" in comp["flagged_compensated_units"]
    assert "balanced_strong" not in comp["flagged_compensated_units"]
    assert "kendall_tau_abs_vs_geom" in comp
    assert "kendall_tau_abs_vs_penalized" in comp


def test_sensitivity_and_ablation_study_structure_and_empty_input() -> None:
    empty_res = run_sensitivity_and_ablation_study([])
    assert empty_res["oat_perturbation"] == {}
    assert empty_res["lodo_ablation"] == {}
    assert empty_res["monte_carlo"]["top1_stability_rate"] == 0.0

    study = run_sensitivity_and_ablation_study(_sample_units(), delta=0.10, n_samples=25, seed=7)
    assert set(study["oat_perturbation"].keys()) == set(DIMENSIONS)
    assert set(study["lodo_ablation"].keys()) == set(DIMENSIONS)
    assert 0.0 <= study["monte_carlo"]["top1_stability_rate"] <= 1.0
    assert study["monte_carlo"]["top1_stability_rate"] == 1.0


def test_failure_taxonomy_extracts_endpoints_and_classifies_root_causes() -> None:
    code = """
def test_sample(client):
    oid = 42
    client.get("/products?sort_by=price&order=desc")
    client.patch(f"/orders/{oid}/cancel")
    client.post("/v2/ghost-endpoint")
"""
    valid_paths = {"/products", "/orders/{order_id}/cancel", "/orders"}
    called = extract_called_endpoints(code)
    assert "/products" in called
    assert "/orders/{param}/cancel" in called
    assert find_hallucinated_endpoints(code, valid_paths) == ["/v2/ghost-endpoint"]

    # Syntax / extraction error takes top priority
    syn_res = classify_run_failures(
        code="def broken(:",
        csr=0.0,
        passed_clean_s0=False,
        s0_error_types=(),
        killed_fault_ids=[],
        target_fault_ids=("F01", "F13"),
        status_only_tests=0,
        empty_tests=0,
        tautological_oracles=0,
        valid_paths=valid_paths,
    )
    assert syn_res["primary_root_cause"] == "Syntax / Extraction Error"

    # Schema key hallucination on S0 failure
    key_res = classify_run_failures(
        code="def test_ok(client):\n    assert client.get('/products').json()['missing_key']\n",
        csr=1.0,
        passed_clean_s0=False,
        s0_error_types=("KeyError",),
        killed_fault_ids=[],
        target_fault_ids=("F01",),
        status_only_tests=0,
        empty_tests=0,
        tautological_oracles=0,
        valid_paths=valid_paths,
    )
    assert key_res["primary_root_cause"] == "Schema Key Hallucination"

    # Clean S0 missing F13/F14 (Concurrency Blindness) and F15 (Metamorphic Invariant Gap)
    sem_res = classify_run_failures(
        code="def test_ok(client):\n    assert client.get('/products').status_code == 200\n",
        csr=1.0,
        passed_clean_s0=True,
        s0_error_types=(),
        killed_fault_ids=["F01"],
        target_fault_ids=("F01", "F13", "F14", "F15"),
        status_only_tests=1,
        empty_tests=0,
        tautological_oracles=0,
        valid_paths=valid_paths,
    )
    assert sem_res["counts_by_category"]["Concurrency Blindness"] == 2
    assert sem_res["counts_by_category"]["Metamorphic Invariant Gap"] == 1
    assert sem_res["counts_by_category"]["Status-Only Blindness"] == 1
    assert sem_res["primary_root_cause"] == "Concurrency Blindness"

    unit_tax = aggregate_unit_taxonomy([sem_res, key_res])
    cohort_tax = aggregate_cohort_taxonomy({"u1": unit_tax})
    assert cohort_tax["total_failure_signals"] > 0
    assert math.isclose(sum(cohort_tax["share_by_category"].values()), 1.0, abs_tol=1e-3)


def test_ast_mutation_generation_and_oes_calibration() -> None:
    info = check_mutmut_available()
    assert info["backend"] in {"mutmut", "ast_mutator"}

    mutants = generate_service_mutants(max_mutants=4)
    assert len(mutants) == 4
    for mut in mutants:
        ast.parse(mut.mutated_source)  # Must be syntactically valid Python

    # Failing S0 suite gets 0.0 mutation score
    bad_res = evaluate_suite_mutation_score(
        "def test_fail(client):\n    assert False\n",
        mutants=mutants,
    )
    assert bad_res.passed_clean_s0 is False
    assert bad_res.mutation_score == 0.0

    # Human baseline kills mutants on clean S0
    baseline_path = (
        Path(__file__).resolve().parents[1] / "sut" / "tests" / "test_human_baseline.py"
    )
    human_res = evaluate_suite_mutation_score(
        baseline_path.read_text(encoding="utf-8"),
        mutants=mutants,
    )
    assert human_res.passed_clean_s0 is True
    assert human_res.killed_mutants > 0

    calib = calibrate_oes_with_mutation(
        [
            ("u1", 0.95, 0.90),
            ("u2", 0.70, 0.65),
            ("u3", 0.40, 0.35),
            ("u4", 0.15, 0.10),
        ]
    )
    assert calib["sample_size"] == 4
    assert calib["is_calibrated"] is True
    assert calib["spearman_rho"] >= 0.99
    assert math.isclose(calib["mae"], 0.05, abs_tol=1e-4)

    empty_calib = calibrate_oes_with_mutation([])
    assert empty_calib["sample_size"] == 0
    assert empty_calib["is_calibrated"] is False


def test_pareto_frontier_partitions_optimal_and_dominated_configs() -> None:
    points = [
        {"unit_id": "cheap_good", "avg_tokens_per_run": 1000.0, "t_apit_abs": 0.85},
        {"unit_id": "expensive_best", "avg_tokens_per_run": 3000.0, "t_apit_abs": 0.96},
        {"unit_id": "dominated_slow", "avg_tokens_per_run": 2500.0, "t_apit_abs": 0.80},
    ]
    res = compute_pareto_frontier(points, x_key="avg_tokens_per_run", y_key="t_apit_abs")
    assert res["frontier_unit_ids"] == ["cheap_good", "expensive_best"]
    assert res["dominated_unit_ids"] == ["dominated_slow"]
