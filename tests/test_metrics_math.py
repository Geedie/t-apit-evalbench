"""Unit tests for SCE, S_JSD, OES, T-APIT_abs, T-APIT_ent, and Quality Gate."""

from __future__ import annotations

import math
from metrics.ast_stability import compute_s_jsd, compute_sce, evaluate_generation_stability
from metrics.oracle_analyzer import compute_oes
from metrics.t_apit import (
    TAPITUnitInput,
    compute_cohort_t_apit_ent,
    compute_t_apit_abs,
    evaluate_quality_gate,
)


def test_identical_code_has_unit_sce_and_jsd() -> None:
    code = "def test_a():\n    assert 1 == 1\n"
    sce, jsd = evaluate_generation_stability([code, code, code], depth=3)
    assert math.isclose(sce, 1.0, rel_tol=1e-6)
    assert math.isclose(jsd, 1.0, rel_tol=1e-6)


def test_divergent_code_lowers_sce_and_jsd() -> None:
    c1 = "def test_a():\n    r = client.get('/products')\n    assert r.status_code == 200\n"
    c2 = "def test_b():\n    for i in range(5):\n        x = client.post('/orders', json={'a': i})\n    assert x.json()['total'] > 10\n"
    sce, jsd = evaluate_generation_stability([c1, c2], depth=3)
    assert 0.0 < sce < 1.0
    assert 0.0 <= jsd < 1.0


def test_oes_zero_when_s0_fails() -> None:
    res = compute_oes(
        passed_clean_s0=False,
        killed_fault_ids=["F01", "F02"],
        total_faults=12,
        trivial_oracle_ratio=0.0,
    )
    assert res.oes == 0.0


def test_oes_penalizes_trivial_oracles() -> None:
    res = compute_oes(
        passed_clean_s0=True,
        killed_fault_ids=["F01", "F02", "F03", "F04", "F05", "F06"],
        total_faults=12,
        trivial_oracle_ratio=0.5,
        penalty_lambda=0.5,
    )
    # (6/12) * (1 - 0.5 * 0.5) = 0.5 * 0.75 = 0.375
    assert math.isclose(res.oes, 0.375, abs_tol=1e-4)


def test_t_apit_cohort_entropy_weights_and_gate() -> None:
    u_good = TAPITUnitInput("good", 1.0, 0.96, 0.92, 1.0, 0.95, 1.0, 0, 0, 0)
    u_weak = TAPITUnitInput("weak", 0.6, 0.70, 0.10, 0.4, 0.50, 0.8, 1, 1, 0)
    scores, weights = compute_cohort_t_apit_ent([u_good, u_weak])
    assert math.isclose(sum(weights.values()), 1.0, abs_tol=1e-4)
    assert scores["good"] > scores["weak"]

    assert evaluate_quality_gate(u_good, compute_t_apit_abs(u_good)).passed is True
    bad_gate = evaluate_quality_gate(u_weak, compute_t_apit_abs(u_weak))
    assert bad_gate.passed is False
    assert len(bad_gate.violations) >= 3
