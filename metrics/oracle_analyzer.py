"""Oracle Effectiveness Score (OES) computation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OESResult:
    passed_clean_s0: bool
    killed_faults: int
    total_faults: int
    trivial_oracle_ratio: float
    oes: float


def compute_oes(
    *,
    passed_clean_s0: bool,
    killed_fault_ids: list[str],
    total_faults: int,
    trivial_oracle_ratio: float,
    penalty_lambda: float = 0.5,
) -> OESResult:
    """Computes OES(T) = P(T, S_0) * (killed / M) * (1 - lambda * rho_trivial)."""
    if not passed_clean_s0 or total_faults <= 0:
        return OESResult(
            passed_clean_s0=passed_clean_s0,
            killed_faults=0,
            total_faults=total_faults,
            trivial_oracle_ratio=trivial_oracle_ratio,
            oes=0.0,
        )

    rho = max(0.0, min(1.0, trivial_oracle_ratio))
    kill_rate = len(set(killed_fault_ids)) / total_faults
    score = max(0.0, min(1.0, kill_rate * (1.0 - penalty_lambda * rho)))
    return OESResult(
        passed_clean_s0=True,
        killed_faults=len(set(killed_fault_ids)),
        total_faults=total_faults,
        trivial_oracle_ratio=round(rho, 4),
        oes=round(score, 4),
    )
