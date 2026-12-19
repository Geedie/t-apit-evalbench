"""Multidimensional T-APIT index (absolute CI/CD mode and Shannon-Entropy cohort mode)."""

from __future__ import annotations

import math
from dataclasses import dataclass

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
