"""ISTQB CT-AI v2.0 & CT-GenAI v1.1 foundation metrics for T-APIT EvalBench."""

from __future__ import annotations

import math
from typing import Any

from fastapi.testclient import TestClient

from harness.container_env import isolated_db_environment
from sut.app.database import reset_and_seed_db
from sut.app.fault_flags import fault_switchboard
from sut.app.main import create_app


def compute_oracle_confusion_metrics(
    tp: int,
    fp: int,
    fn: int,
    tn: int,
) -> dict[str, float | int]:
    """Compute ISTQB CT-AI v2.0 (Ch. 3, p. 34) Confusion Matrix metrics."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1_score = (
        2.0 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    total = tp + fp + fn + tn
    accuracy = (tp + tn) / total if total > 0 else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1_score, 4),
        "accuracy": round(accuracy, 4),
    }


def compute_margin_of_error(
    values: list[float],
    confidence_z: float | None = None,
) -> dict[str, float | int]:
    """Compute ISTQB CT-AI v2.0 (Ch. 5, pp. 57-58) Margin of Error at 95% CL (Student's t)."""
    n = len(values)
    if n == 0:
        return {"n": 0, "mean": 0.0, "std_dev": 0.0, "moe_95_cl": 0.0, "ci_low": 0.0, "ci_high": 0.0}
    mean = sum(values) / n
    if n == 1:
        return {
            "n": 1,
            "mean": round(mean, 4),
            "std_dev": 0.0,
            "moe_95_cl": 0.0,
            "ci_low": round(mean, 4),
            "ci_high": round(mean, 4),
        }
    variance = sum((x - mean) ** 2 for x in values) / (n - 1)
    std_dev = math.sqrt(variance)
    if confidence_z is None:
        from scipy import stats as scipy_stats

        crit = float(scipy_stats.t.ppf(0.975, df=n - 1))
    else:
        crit = confidence_z
    moe = crit * (std_dev / math.sqrt(n))
    return {
        "n": n,
        "mean": round(mean, 4),
        "std_dev": round(std_dev, 4),
        "moe_95_cl": round(moe, 4),
        "ci_low": round(max(0.0, mean - moe), 4),
        "ci_high": round(min(1.0, mean + moe), 4),
    }


def estimate_energy_and_co2(
    total_tokens: int,
    wh_per_1k_tokens: float = 0.35,
    co2_g_per_kwh: float = 475.0,
) -> dict[str, float | int]:
    """Estimate energy (Wh) and CO2 footprint (g) per ISTQB CT-GenAI v1.1 (p. 40)."""
    tokens = max(0, int(total_tokens))
    energy_wh = (tokens / 1000.0) * wh_per_1k_tokens
    co2_grams = (energy_wh / 1000.0) * co2_g_per_kwh
    return {
        "total_tokens": tokens,
        "energy_wh": round(energy_wh, 4),
        "co2_grams": round(co2_grams, 4),
    }


def run_metamorphic_relations_check() -> dict[str, Any]:
    """Execute 3 live Metamorphic Relations (ISTQB CT-AI v2.0, pp. 59-60) on Order SUT."""
    app = create_app()
    relations: list[dict[str, Any]] = []

    with isolated_db_environment(), fault_switchboard.activate(None):
        with TestClient(app) as client:
            tok_resp = client.post(
                "/auth/token",
                json={"username": "alice", "password": "alice-pass"},
            )
            if tok_resp.status_code != 200:
                return {
                    "passed": False,
                    "passed_count": 0,
                    "total_count": 3,
                    "relations": [],
                    "error": f"Auth failed: {tok_resp.status_code}",
                }
            headers = {"Authorization": f"Bearer {tok_resp.json()['access_token']}"}

            # MR1: Quantity Monotonicity (q=3 > q=1 => total_2 > total_1)
            r1 = client.post("/orders", json={"items": [{"product_id": 2, "quantity": 1}]}, headers=headers)
            r2 = client.post("/orders", json={"items": [{"product_id": 2, "quantity": 3}]}, headers=headers)
            mr1_pass = (
                r1.status_code in (200, 201)
                and r2.status_code in (200, 201)
                and float(r2.json()["order_total"]) > float(r1.json()["order_total"])
            )
            relations.append({
                "id": "MR1_Monotonicity",
                "passed": mr1_pass,
                "detail": f"q1={r1.json().get('order_total')} < q3={r2.json().get('order_total')}",
            })

            # MR2: Item Permutation Invariance ([mouse, keyb] == [keyb, mouse])
            ra = client.post(
                "/orders",
                json={"items": [{"product_id": 2, "quantity": 1}, {"product_id": 3, "quantity": 1}]},
                headers=headers,
            )
            rb = client.post(
                "/orders",
                json={"items": [{"product_id": 3, "quantity": 1}, {"product_id": 2, "quantity": 1}]},
                headers=headers,
            )
            mr2_pass = (
                ra.status_code in (200, 201)
                and rb.status_code in (200, 201)
                and abs(float(ra.json()["order_total"]) - float(rb.json()["order_total"])) < 1e-6
            )
            relations.append({
                "id": "MR2_PermutationInvariance",
                "passed": mr2_pass,
                "detail": f"orderA={ra.json().get('order_total')} == orderB={rb.json().get('order_total')}",
            })

            # MR3: Discount Monotonicity (SAVE15 < SAVE10)
            rd10 = client.post(
                "/orders",
                json={"items": [{"product_id": 2, "quantity": 2}], "coupon_code": "SAVE10"},
                headers=headers,
            )
            rd15 = client.post(
                "/orders",
                json={"items": [{"product_id": 2, "quantity": 2}], "coupon_code": "SAVE15"},
                headers=headers,
            )
            mr3_pass = (
                rd10.status_code in (200, 201)
                and rd15.status_code in (200, 201)
                and float(rd15.json()["order_total"]) < float(rd10.json()["order_total"])
            )
            relations.append({
                "id": "MR3_DiscountMonotonicity",
                "passed": mr3_pass,
                "detail": f"SAVE15={rd15.json().get('order_total')} < SAVE10={rd10.json().get('order_total')}",
            })

    passed_count = sum(1 for r in relations if r["passed"])
    return {
        "passed": passed_count == len(relations),
        "passed_count": passed_count,
        "total_count": len(relations),
        "relations": relations,
    }
