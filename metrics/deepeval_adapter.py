"""DeepEval adapter + deterministic offline semantic oracle alignment scorer."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class DeepEvalStatus:
    available: bool
    detail: str


@dataclass(frozen=True)
class OracleAlignmentResult:
    mode: str
    alignment_score: float
    matched_rules: list[str]


def check_deepeval_available() -> DeepEvalStatus:
    try:
        import deepeval  # type: ignore  # noqa: F401

        return DeepEvalStatus(available=True, detail="deepeval installed")
    except ImportError:
        return DeepEvalStatus(
            available=False,
            detail="deepeval not installed; using deterministic AST/rule alignment evaluator",
        )


def evaluate_semantic_oracle_alignment(
    test_code: str, spec_rules: list[str] | None = None
) -> OracleAlignmentResult:
    """Evaluates how well test assertions align with domain semantic rules."""
    rules = spec_rules or [
        "stock_available",
        "limit",
        "BOUNDARY50",
        "order_total",
        "final_price",
        "sort_by=price",
        "EXPIRED20",
        "cancel",
        "Idempotency-Key",
    ]
    status = check_deepeval_available()
    if status.available and os.getenv("OPENAI_API_KEY"):
        try:
            from deepeval.metrics import GEval  # type: ignore
            from deepeval.test_case import LLMTestCase, LLMTestCaseParams  # type: ignore

            metric = GEval(
                name="SemanticOracleAlignment",
                criteria="Check whether the API test suite asserts business invariants rather than status==200 only.",
                evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
            )
            tc = LLMTestCase(input=", ".join(rules), actual_output=test_code[:4000])
            metric.measure(tc)
            score = round(float(metric.score or 0.0), 4)
            return OracleAlignmentResult(mode="deepeval_geval", alignment_score=score, matched_rules=rules)
        except Exception:
            pass

    matched = [r for r in rules if r in test_code]
    score = round(len(matched) / max(1, len(rules)), 4)
    return OracleAlignmentResult(
        mode="deterministic_rule_alignment",
        alignment_score=score,
        matched_rules=matched,
    )
