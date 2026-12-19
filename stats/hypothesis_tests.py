"""Non-parametric hypothesis testing, Bootstrap CI, Tail-Risk P25, and TTKT."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from scipy import stats


@dataclass(frozen=True)
class TailAndCostSummary:
    median: float
    p25: float
    sub_50_failure_rate: float
    bootstrap_ci_95: tuple[float, float]
    trusted_tests_per_1k_tokens: float


def compute_tail_and_cost_metrics(
    scores: list[float],
    *,
    trusted_test_count: int,
    total_tokens: int,
    seed: int = 42,
) -> TailAndCostSummary:
    if not scores:
        return TailAndCostSummary(0.0, 0.0, 1.0, (0.0, 0.0), 0.0)

    arr = np.asarray(scores, dtype=float)
    median = float(np.median(arr))
    p25 = float(np.percentile(arr, 25))
    sub_50 = float(np.mean(arr < 0.50))

    if len(arr) >= 2 and np.std(arr) > 0:
        rng = np.random.default_rng(seed)
        boot = rng.choice(arr, size=(1000, len(arr)), replace=True).mean(axis=1)
        ci_low, ci_high = float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
    else:
        ci_low = ci_high = float(np.mean(arr))

    ttkt = (trusted_test_count / (total_tokens / 1000.0)) if total_tokens > 0 else 0.0
    return TailAndCostSummary(
        median=round(median, 4),
        p25=round(p25, 4),
        sub_50_failure_rate=round(sub_50, 4),
        bootstrap_ci_95=(round(ci_low, 4), round(ci_high, 4)),
        trusted_tests_per_1k_tokens=round(ttkt, 4),
    )


def run_kruskal_wallis(groups: list[list[float]]) -> tuple[float, float]:
    """Non-parametric Kruskal-Wallis H-test across independent strategy/model groups."""
    valid = [g for g in groups if len(g) > 0]
    if len(valid) < 2:
        return (0.0, 1.0)
    # Check if all values across all groups are identical
    flat = [v for g in valid for v in g]
    if len(set(flat)) <= 1:
        return (0.0, 1.0)
    stat, p_val = stats.kruskal(*valid)
    return (round(float(stat), 4), round(float(p_val), 6))


def run_friedman(blocks: list[list[float]]) -> tuple[float, float]:
    """Non-parametric Friedman test across k >= 3 paired treatments."""
    if len(blocks) < 3 or any(len(b) < 2 for b in blocks) or len({len(b) for b in blocks}) > 1:
        return (0.0, 1.0)
    flat = [v for b in blocks for v in b]
    if len(set(flat)) <= 1:
        return (0.0, 1.0)
    stat, p_val = stats.friedmanchisquare(*blocks)
    return (round(float(stat), 4), round(float(p_val), 6))


def run_kendall_tau(x: list[float], y: list[float]) -> tuple[float, float]:
    """Computes Kendall rank correlation tau between two metrics (e.g., Coverage vs T-APIT)."""
    if len(x) < 2 or len(x) != len(y) or len(set(x)) <= 1 or len(set(y)) <= 1:
        return (0.0, 1.0)
    tau, p_val = stats.kendalltau(x, y)
    return (round(float(tau), 4), round(float(p_val), 6))
