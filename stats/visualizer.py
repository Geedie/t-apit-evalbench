"""Matplotlib headless chart generator for T-APIT EvalBench thesis figures."""

from __future__ import annotations

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def generate_charts(units: list[dict], entropy_weights: dict[str, float], charts_dir: Path) -> list[str]:
    """Generates 3 publication-ready PNG figures into charts_dir and returns filenames."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    generated: list[str] = []

    names = [u["unit_id"].replace("commercial-llm-profile::", "LLM:").replace("quantized-slm-q4-profile::", "SLM:") for u in units]
    medians = [u["metrics"]["oes_median"] for u in units]
    p25s = [u["metrics"]["tail_risk_p25"] for u in units]

    # 1. Median OES vs P25 Tail-Risk OES
    x = np.arange(len(names))
    width = 0.36
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.bar(x - width / 2, medians, width, label="Median OES", color="#2563eb")
    ax.bar(x + width / 2, p25s, width, label="P25 Tail-Risk OES", color="#dc2626")
    ax.set_ylabel("Oracle Effectiveness Score (OES)")
    ax.set_title("Median vs. P25 Tail-Risk OES Across Configurations")
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=30, ha="right", fontsize=8)
    ax.set_ylim(0, 1.12)
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    p1 = charts_dir / "p25_tail_risk.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated.append(p1.name)

    # 2. Coverage (D_SC) vs T-APIT_abs
    covs = [u["dimensions_absolute"]["D_SC"] for u in units]
    tapits = [u["metrics"]["t_apit_abs"] for u in units]
    fig, ax = plt.subplots(figsize=(7.2, 4.8))
    ax.scatter(covs, tapits, c="#059669", s=70, alpha=0.85, edgecolors="#064e3b")
    for lbl, cx, ty in zip(names, covs, tapits, strict=True):
        ax.annotate(lbl, (cx, ty), textcoords="offset points", xytext=(5, 4), fontsize=7)
    ax.set_xlabel("Stateful & White-Box Coverage (D_SC)")
    ax.set_ylabel("T-APIT_abs")
    ax.set_title("Coverage vs. Multidimensional Trustworthiness (T-APIT_abs)")
    ax.set_xlim(0.0, 1.08)
    ax.set_ylim(0.4, 1.08)
    ax.grid(True, linestyle="--", alpha=0.4)
    fig.tight_layout()
    p2 = charts_dir / "coverage_vs_tapit.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated.append(p2.name)

    # 3. Shannon Entropy Objective Weights
    dims = list(entropy_weights.keys())
    w_vals = [entropy_weights[d] for d in dims]
    fig, ax = plt.subplots(figsize=(7.0, 4.0))
    ax.barh(dims, w_vals, color="#7c3aed")
    ax.set_xlabel("Objective Weight (Shannon Entropy)")
    ax.set_title("T-APIT Dimension Discriminating Weights")
    ax.set_xlim(0, max(0.5, max(w_vals) + 0.08))
    ax.grid(axis="x", linestyle="--", alpha=0.4)
    fig.tight_layout()
    p3 = charts_dir / "shannon_entropy_weights.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated.append(p3.name)

    return generated
