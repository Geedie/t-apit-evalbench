"""Unit tests for non-parametric hypothesis tests and tail-risk metrics."""

from __future__ import annotations

from stats.hypothesis_tests import (
    compute_tail_and_cost_metrics,
    run_friedman,
    run_kendall_tau,
    run_kruskal_wallis,
)


def test_tail_and_cost_metrics() -> None:
    summary = compute_tail_and_cost_metrics(
        [0.9, 0.85, 0.4, 0.95, 0.8],
        trusted_test_count=4,
        total_tokens=2000,
    )
    assert summary.median == 0.85
    assert summary.p25 == 0.8
    assert summary.sub_50_failure_rate == 0.2
    assert summary.trusted_tests_per_1k_tokens == 2.0
    assert summary.bootstrap_ci_95[0] <= summary.bootstrap_ci_95[1]


def test_non_parametric_stat_helpers() -> None:
    h_stat, p_kw = run_kruskal_wallis([[0.2, 0.3, 0.25], [0.85, 0.90, 0.92]])
    assert h_stat > 0.0 and p_kw < 0.1

    chi2, p_fr = run_friedman([[0.2, 0.3, 0.25], [0.5, 0.55, 0.6], [0.85, 0.9, 0.95]])
    assert chi2 >= 0.0 and 0.0 <= p_fr <= 1.0

    tau, p_tau = run_kendall_tau([0.2, 0.5, 0.8, 1.0], [0.3, 0.55, 0.82, 0.95])
    assert tau == 1.0 and p_tau < 0.1

    assert run_friedman([[0.2], [0.5], [0.8]]) == (0.0, 1.0)
    assert run_friedman([[0.2, 0.3], [0.5], [0.8, 0.9]]) == (0.0, 1.0)
