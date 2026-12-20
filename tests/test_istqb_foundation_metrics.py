"""Unit tests for ISTQB CT-AI v2.0 & CT-GenAI v1.1 foundation metrics."""

from __future__ import annotations

from pathlib import Path
import pytest

from metrics.deepeval_adapter import evaluate_semantic_oracle_alignment
from metrics.istqb_ai_metrics import (
    compute_margin_of_error,
    compute_oracle_confusion_metrics,
    estimate_energy_and_co2,
    run_metamorphic_relations_check,
)


def test_confusion_matrix_metrics() -> None:
    res = compute_oracle_confusion_metrics(tp=10, fp=2, fn=2, tn=16)
    assert abs(res["precision"] - 0.8333) < 1e-4
    assert abs(res["recall"] - 0.8333) < 1e-4
    assert abs(res["f1_score"] - 0.8333) < 1e-4
    assert abs(res["accuracy"] - 0.8667) < 1e-4


def test_margin_of_error_95_cl() -> None:
    stats = compute_margin_of_error([0.9, 0.92, 0.88, 0.91, 0.89])
    assert stats["n"] == 5
    assert 0.89 < stats["mean"] < 0.91
    assert stats["moe_95_cl"] > 0.0
    assert stats["ci_low"] < stats["mean"] < stats["ci_high"]


def test_energy_and_co2_estimator() -> None:
    res = estimate_energy_and_co2(total_tokens=10_000)
    assert res["total_tokens"] == 10_000
    assert res["energy_wh"] == 3.5
    assert res["co2_grams"] == 1.6625


def test_metamorphic_relations_pass_on_clean_sut() -> None:
    res = run_metamorphic_relations_check()
    assert res["passed"] is True
    assert res["passed_count"] == 3
    assert res["total_count"] == 3


def test_prompts_follow_ct_genai_6_component_structure() -> None:
    prompts_dir = Path(__file__).resolve().parent.parent / "generators" / "prompts"
    required_tags = [
        "[ROLE]",
        "[CONTEXT]",
        "[INSTRUCTION]",
        "[INPUT DATA]",
        "[CONSTRAINTS]",
        "[OUTPUT FORMAT]",
    ]
    for name in ("zero_shot.j2", "few_shot.j2", "coc.j2", "combined.j2"):
        content = (prompts_dir / name).read_text(encoding="utf-8")
        for tag in required_tags:
            assert tag in content, f"Missing {tag} in {name}"
        assert "{{ openapi_summary }}" in content


def test_deepeval_adapter_strips_comments_and_supports_ollama_judge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVALBENCH_LOCAL_JUDGE_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    commented_code = "# stock_available BOUNDARY50 EXPIRED20 order_total\ndef test_ok():\n    assert 1 == 1\n"
    res = evaluate_semantic_oracle_alignment(commented_code)
    assert res.mode == "deterministic_rule_alignment"
    assert res.alignment_score == 0.0

    monkeypatch.setenv("EVALBENCH_LOCAL_JUDGE_MODEL", "qwen2.5-coder:7b")

    class _MockOllamaResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"response": "0.875"}

    monkeypatch.setattr("metrics.deepeval_adapter.httpx.post", lambda *a, **kw: _MockOllamaResp())
    ollama_res = evaluate_semantic_oracle_alignment("def test_x(): assert True")
    assert ollama_res.mode == "ollama_local_judge"
    assert ollama_res.alignment_score == 0.875
