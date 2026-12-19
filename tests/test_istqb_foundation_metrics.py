"""Unit tests for ISTQB CT-AI v2.0 & CT-GenAI v1.1 foundation metrics."""

from __future__ import annotations

from pathlib import Path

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
