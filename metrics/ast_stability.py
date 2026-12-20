"""Execution-free AST structural stability metrics: SCE and S_JSD (Song et al., 2025)."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from itertools import combinations

import tree_sitter_python as tspython
from tree_sitter import Language, Node, Parser

PY_LANGUAGE = Language(tspython.language())


@dataclass(frozen=True)
class StabilityPairResult:
    sce: float
    s_jsd: float


def _subtree_signature(node: Node, source_bytes: bytes, depth: int) -> str:
    """Builds a bounded-depth structural signature focusing on AST node types & API tokens."""
    if depth <= 0 or node.child_count == 0:
        if node.type in ("identifier", "string_content", "string_fragment", "integer", "float", "number"):
            text = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")
            return f"{node.type}:{text[:32]}"
        return node.type

    child_sigs = ",".join(
        _subtree_signature(child, source_bytes, depth - 1)
        for child in node.children
        if child.is_named
    )
    return f"{node.type}({child_sigs})"


def extract_subtree_distribution(code: str, *, depth: int = 3) -> dict[str, float]:
    """Extracts normalized probability distribution of depth-d AST subtrees in O(n*d)."""
    parser = Parser(PY_LANGUAGE)
    source_bytes = code.encode("utf-8")
    tree = parser.parse(source_bytes)

    counts: Counter[str] = Counter()
    stack: list[Node] = [tree.root_node]
    while stack:
        current = stack.pop()
        if current.is_named:
            counts[_subtree_signature(current, source_bytes, depth)] += 1
        stack.extend(current.children)

    total = sum(counts.values())
    if total == 0:
        return {"empty": 1.0}
    return {k: v / total for k, v in counts.items()}


def _shannon_entropy(dist: dict[str, float]) -> float:
    return -sum(p * math.log2(p) for p in dist.values() if p > 0.0)


def compute_sce(p_dist: dict[str, float], q_dist: dict[str, float], *, eps: float = 1e-9) -> float:
    """Computes Structural Cross-Entropy ratio SCE(P, Q) = H(Q) / H(P, Q) in (0, 1]."""
    support = set(p_dist.keys()) | set(q_dist.keys())
    h_q = _shannon_entropy(q_dist)
    if h_q == 0.0:
        # Degenerate single-token distribution: identical iff P == Q
        return 1.0 if p_dist == q_dist else eps

    h_pq = 0.0
    for u in support:
        p_u = p_dist.get(u, 0.0)
        if p_u > 0.0:
            q_u = q_dist.get(u, 0.0)
            q_smooth = q_u if q_u > 0.0 else eps
            h_pq -= p_u * math.log2(q_smooth)

    if h_pq <= 0.0:
        return 1.0
    ratio = h_q / h_pq
    return max(0.0, min(1.0, ratio))


def compute_s_jsd(p_dist: dict[str, float], q_dist: dict[str, float]) -> float:
    """Computes symmetric Jensen-Shannon similarity S_JSD(P, Q) = 1 - D_JS(P || Q) in [0, 1]."""
    support = set(p_dist.keys()) | set(q_dist.keys())
    midpoint = {u: 0.5 * (p_dist.get(u, 0.0) + q_dist.get(u, 0.0)) for u in support}
    d_js = _shannon_entropy(midpoint) - 0.5 * (_shannon_entropy(p_dist) + _shannon_entropy(q_dist))
    d_js = max(0.0, min(1.0, d_js))
    return 1.0 - d_js


def evaluate_generation_stability(
    codes: list[str], *, depth: int = 3
) -> tuple[float, float]:
    """Returns (mean_sce, mean_s_jsd) across all unique pairs among k generated suites."""
    if len(codes) < 2:
        return (1.0, 1.0)

    dists = [extract_subtree_distribution(c, depth=depth) for c in codes]
    sce_scores: list[float] = []
    jsd_scores: list[float] = []
    for p_dist, q_dist in combinations(dists, 2):
        sce_scores.append(compute_sce(p_dist, q_dist))
        jsd_scores.append(compute_s_jsd(p_dist, q_dist))

    return (
        sum(sce_scores) / len(sce_scores),
        sum(jsd_scores) / len(jsd_scores),
    )
