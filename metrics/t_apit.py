"""Multidimensional T-APIT index (absolute CI/CD mode and Shannon-Entropy cohort mode)."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np
from scipy import stats

DIMENSIONS: tuple[str, ...] = ("D_EV", "D_ST", "D_SO", "D_SC", "D_HY")

DEFAULT_DOMAIN_WEIGHTS: dict[str, float] = {
    "D_EV": 0.20,
    "D_ST": 0.20,
    "D_SO": 0.30,
    "D_SC": 0.15,
    "D_HY": 0.15,
}


@dataclass(frozen=True)
class QualityGateResult:
    passed: bool
    violations: list[str]


@dataclass(frozen=True)
class TAPITUnitInput:
    unit_id: str
    d_ev: float
    d_st: float
    d_so: float
    d_sc: float
    d_hy: float
    nfr: float
    empty_tests: int
    tautological_oracles: int
    hardcoded_secrets: int

    def as_dict(self) -> dict[str, float]:
        return {
            "D_EV": self.d_ev,
            "D_ST": self.d_st,
            "D_SO": self.d_so,
            "D_SC": self.d_sc,
            "D_HY": self.d_hy,
        }


def compute_t_apit_abs(
    unit: TAPITUnitInput, weights: dict[str, float] | None = None
) -> float:
    """Computes bounded absolute T-APIT_abs in [0, 1] for CI/CD quality gates."""
    w = weights or DEFAULT_DOMAIN_WEIGHTS
    dims = unit.as_dict()
    score = sum(w[d] * max(0.0, min(1.0, dims[d])) for d in DIMENSIONS)
    return round(score, 4)


def compute_cohort_t_apit_ent(
    units: list[TAPITUnitInput],
) -> tuple[dict[str, float], dict[str, float]]:
    """
    Computes cohort-relative min-max normalized scores and objective Shannon Entropy weights
    adapted from Slotkiene & Makaris (2026, Equations 20-32).
    Returns (unit_scores, entropy_weights).
    """
    if not units:
        return {}, {d: 1.0 / len(DIMENSIONS) for d in DIMENSIONS}
    if len(units) == 1:
        eq = 1.0 / len(DIMENSIONS)
        return {units[0].unit_id: compute_t_apit_abs(units[0])}, {d: eq for d in DIMENSIONS}

    # Cohort-relative N+ min-max normalization per dimension
    norm_matrix: dict[str, dict[str, float]] = {u.unit_id: {} for u in units}
    for d in DIMENSIONS:
        vals = [u.as_dict()[d] for u in units]
        z_min, z_max = min(vals), max(vals)
        span = z_max - z_min
        for u in units:
            val = u.as_dict()[d]
            norm_matrix[u.unit_id][d] = 1.0 if span == 0.0 else (val - z_min) / span

    # Shannon Entropy weights across cohort
    n_units = len(units)
    ln_g = math.log(n_units)
    diversities: dict[str, float] = {}
    for d in DIMENSIONS:
        col_sum = sum(norm_matrix[u.unit_id][d] for u in units)
        if col_sum == 0.0:
            diversities[d] = 0.0
            continue
        entropy = 0.0
        for u in units:
            p_gd = norm_matrix[u.unit_id][d] / col_sum
            if p_gd > 0.0:
                entropy -= p_gd * math.log(p_gd)
        e_d = entropy / ln_g
        diversities[d] = max(0.0, 1.0 - e_d)

    total_div = sum(diversities.values())
    if total_div == 0.0:
        weights = {d: 1.0 / len(DIMENSIONS) for d in DIMENSIONS}
    else:
        weights = {d: round(diversities[d] / total_div, 6) for d in DIMENSIONS}

    scores = {
        u.unit_id: round(sum(weights[d] * norm_matrix[u.unit_id][d] for d in DIMENSIONS), 4)
        for u in units
    }
    return scores, weights


def evaluate_quality_gate(unit: TAPITUnitInput, t_apit_abs: float) -> QualityGateResult:
    """Enforces deterministic CI/CD quality gate thresholds."""
    violations: list[str] = []
    if t_apit_abs < 0.75:
        violations.append(f"t_apit_abs={t_apit_abs:.3f} < 0.75")
    if unit.d_so < 0.80:
        violations.append(f"oes={unit.d_so:.3f} < 0.80")
    if unit.nfr < 0.99:
        violations.append(f"nfr={unit.nfr:.3f} < 0.99")
    if unit.empty_tests > 0:
        violations.append(f"empty_tests={unit.empty_tests} > 0")
    if unit.tautological_oracles > 0:
        violations.append(f"tautological_oracles={unit.tautological_oracles} > 0")
    if unit.hardcoded_secrets > 0:
        violations.append(f"hardcoded_secrets={unit.hardcoded_secrets} > 0")
    return QualityGateResult(passed=len(violations) == 0, violations=violations)


def _normalize_weights(weights: dict[str, float] | None) -> dict[str, float]:
    raw = weights or DEFAULT_DOMAIN_WEIGHTS
    total = sum(max(0.0, float(raw.get(d, 0.0))) for d in DIMENSIONS)
    if total <= 0.0:
        eq = 1.0 / len(DIMENSIONS)
        return {d: eq for d in DIMENSIONS}
    return {d: max(0.0, float(raw.get(d, 0.0))) / total for d in DIMENSIONS}


def compute_t_apit_geom(
    unit: TAPITUnitInput,
    weights: dict[str, float] | None = None,
    epsilon: float = 0.0,
) -> float:
    """Computes non-compensatory Weighted Geometric Mean T-APIT_geom in [0, 1]."""
    norm_w = _normalize_weights(weights)
    dims = unit.as_dict()
    log_sum = 0.0
    for d, w_d in norm_w.items():
        if w_d <= 0.0:
            continue
        x_d = max(0.0, min(1.0, float(dims[d])))
        if epsilon <= 0.0 and x_d == 0.0:
            return 0.0
        log_sum += w_d * math.log(max(epsilon, x_d))
    return round(max(0.0, min(1.0, math.exp(log_sum))), 4)


def compute_t_apit_penalized(
    unit: TAPITUnitInput,
    weights: dict[str, float] | None = None,
    penalty_alpha: float = 0.5,
) -> float:
    """Computes imbalance-penalized score: mu_w - alpha * sigma_w, bounded in [0, 1]."""
    norm_w = _normalize_weights(weights)
    dims = unit.as_dict()
    clamped = {d: max(0.0, min(1.0, float(dims[d]))) for d in DIMENSIONS}
    mu = sum(norm_w[d] * clamped[d] for d in DIMENSIONS)
    variance = sum(norm_w[d] * ((clamped[d] - mu) ** 2) for d in DIMENSIONS)
    sigma = math.sqrt(max(0.0, variance))
    return round(max(0.0, min(1.0, mu - penalty_alpha * sigma)), 4)


def _safe_kendall(x: list[float], y: list[float]) -> dict[str, float]:
    if len(x) < 2 or len(x) != len(y) or len(set(x)) <= 1 or len(set(y)) <= 1:
        return {"tau": 0.0, "p_value": 1.0}
    tau, p_val = stats.kendalltau(x, y)
    return {"tau": round(float(tau), 4), "p_value": round(float(p_val), 6)}


def compare_aggregation_models(
    units: list[TAPITUnitInput],
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compares linear T-APIT_abs against non-compensatory T-APIT_geom and T-APIT_penalized."""
    per_unit: list[dict[str, Any]] = []
    abs_scores: list[float] = []
    geom_scores: list[float] = []
    pen_scores: list[float] = []
    flagged: list[str] = []

    for u in units:
        s_abs = compute_t_apit_abs(u, weights=weights)
        s_geom = compute_t_apit_geom(u, weights=weights)
        s_pen = compute_t_apit_penalized(u, weights=weights)
        gap = round(s_abs - s_geom, 4)
        gaming_risk = bool(s_abs >= 0.50 and gap >= 0.15)
        if gaming_risk:
            flagged.append(u.unit_id)
        abs_scores.append(s_abs)
        geom_scores.append(s_geom)
        pen_scores.append(s_pen)
        per_unit.append(
            {
                "unit_id": u.unit_id,
                "t_apit_abs": s_abs,
                "t_apit_geom": s_geom,
                "t_apit_penalized": s_pen,
                "compensation_gap": gap,
                "gaming_risk": gaming_risk,
            }
        )

    return {
        "per_unit": per_unit,
        "flagged_compensated_units": flagged,
        "kendall_tau_abs_vs_geom": _safe_kendall(abs_scores, geom_scores),
        "kendall_tau_abs_vs_penalized": _safe_kendall(abs_scores, pen_scores),
    }


def _rank_positions(scores: list[float]) -> list[int]:
    order = sorted(range(len(scores)), key=lambda idx: scores[idx], reverse=True)
    ranks = [0] * len(scores)
    for rank, idx in enumerate(order, start=1):
        ranks[idx] = rank
    return ranks


def run_sensitivity_and_ablation_study(
    units: list[TAPITUnitInput],
    *,
    base_weights: dict[str, float] | None = None,
    delta: float = 0.10,
    n_samples: int = 100,
    seed: int = 42,
) -> dict[str, Any]:
    """Runs OAT ±delta, Monte Carlo ±delta, and Leave-One-Dimension-Out (LODO) ablation."""
    norm_base = _normalize_weights(base_weights)
    if not units:
        return {
            "delta": delta,
            "n_samples": n_samples,
            "oat_perturbation": {},
            "monte_carlo": {
                "mean_kendall_tau": 0.0,
                "min_kendall_tau": 0.0,
                "p05_kendall_tau": 0.0,
                "top1_stability_rate": 0.0,
            },
            "lodo_ablation": {},
        }

    baseline_scores = [compute_t_apit_abs(u, weights=norm_base) for u in units]
    baseline_ranks = _rank_positions(baseline_scores)
    baseline_top_id = units[max(range(len(units)), key=lambda i: baseline_scores[i])].unit_id

    oat: dict[str, dict[str, float]] = {}
    for d in DIMENSIONS:
        w_plus = dict(norm_base)
        w_plus[d] = norm_base[d] * (1.0 + delta)
        s_plus = [compute_t_apit_abs(u, weights=_normalize_weights(w_plus)) for u in units]

        w_minus = dict(norm_base)
        w_minus[d] = max(0.0, norm_base[d] * (1.0 - delta))
        s_minus = [compute_t_apit_abs(u, weights=_normalize_weights(w_minus)) for u in units]

        oat[d] = {
            "tau_plus": _safe_kendall(baseline_scores, s_plus)["tau"],
            "tau_minus": _safe_kendall(baseline_scores, s_minus)["tau"],
        }

    rng = np.random.default_rng(seed)
    mc_taus: list[float] = []
    top1_matches = 0
    for _ in range(max(1, n_samples)):
        mults = rng.uniform(1.0 - delta, 1.0 + delta, size=len(DIMENSIONS))
        w_mc = _normalize_weights(
            {d: norm_base[d] * float(m) for d, m in zip(DIMENSIONS, mults, strict=True)}
        )
        s_mc = [compute_t_apit_abs(u, weights=w_mc) for u in units]
        mc_taus.append(_safe_kendall(baseline_scores, s_mc)["tau"])
        top_id = units[max(range(len(units)), key=lambda i: s_mc[i])].unit_id
        if top_id == baseline_top_id:
            top1_matches += 1

    lodo: dict[str, dict[str, float | int]] = {}
    for d in DIMENSIONS:
        w_lodo = dict(norm_base)
        w_lodo[d] = 0.0
        s_lodo = [compute_t_apit_abs(u, weights=_normalize_weights(w_lodo)) for u in units]
        lodo_ranks = _rank_positions(s_lodo)
        max_shift = max(abs(a - b) for a, b in zip(baseline_ranks, lodo_ranks, strict=True))
        lodo[d] = {
            "kendall_tau": _safe_kendall(baseline_scores, s_lodo)["tau"],
            "max_rank_shift": max_shift,
        }

    arr = np.asarray(mc_taus, dtype=float)
    return {
        "delta": delta,
        "n_samples": max(1, n_samples),
        "oat_perturbation": oat,
        "monte_carlo": {
            "mean_kendall_tau": round(float(np.mean(arr)), 4),
            "min_kendall_tau": round(float(np.min(arr)), 4),
            "p05_kendall_tau": round(float(np.percentile(arr, 5)), 4),
            "top1_stability_rate": round(top1_matches / max(1, n_samples), 4),
        },
        "lodo_ablation": lodo,
    }
