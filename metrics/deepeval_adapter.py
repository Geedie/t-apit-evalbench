"""DeepEval adapter + deterministic offline semantic oracle alignment scorer."""

from __future__ import annotations

import io
import os
import re
import tokenize
from dataclasses import dataclass

import httpx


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


def _strip_python_comments(code: str) -> str:
    """Strips Python # comments so comment-only mentions do not inflate rule alignment."""
    try:
        tokens = [
            tok
            for tok in tokenize.generate_tokens(io.StringIO(code).readline)
            if tok.type != tokenize.COMMENT
        ]
        return tokenize.untokenize(tokens)
    except (tokenize.TokenError, IndentationError):
        return re.sub(r"#.*", "", code)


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
    local_judge_model = os.getenv("EVALBENCH_LOCAL_JUDGE_MODEL", "").strip()
    if local_judge_model:
        try:
            base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
            judge_prompt = (
                "Score from 0.0 to 1.0 how well the test suite asserts these business invariants "
                f"({', '.join(rules)}) rather than status==200 only. Reply with a single float.\n\n"
                f"{test_code[:4000]}"
            )
            resp = httpx.post(
                f"{base_url}/api/generate",
                json={"model": local_judge_model, "prompt": judge_prompt, "stream": False},
                timeout=30.0,
            )
            resp.raise_for_status()
            raw = str(resp.json().get("response", ""))
            m = re.search(r"\b(0(?:\.\d+)?|1(?:\.0+)?)\b", raw)
            if m:
                score = round(max(0.0, min(1.0, float(m.group(1)))), 4)
                return OracleAlignmentResult(
                    mode="ollama_local_judge",
                    alignment_score=score,
                    matched_rules=rules,
                )
        except Exception:
            pass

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

    code_no_comments = _strip_python_comments(test_code)
    matched = [r for r in rules if r in code_no_comments]
    score = round(len(matched) / max(1, len(rules)), 4)
    return OracleAlignmentResult(
        mode="deterministic_rule_alignment",
        alignment_score=score,
        matched_rules=matched,
    )
