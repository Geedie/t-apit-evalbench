"""Root-cause failure taxonomy for AI-generated API test suites."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Any

from evalbench.spec_drift import _path_to_regex

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})
_SCHEMA_KEY_ERRORS = frozenset({"KeyError", "AttributeError", "TypeError", "IndexError"})

FAULT_ROOT_CAUSE_MAP: dict[str, str] = {
    "F01": "Wrong Boundary",
    "F02": "Wrong Boundary",
    "F03": "Wrong Boundary",
    "F07": "Wrong Boundary",
    "F08": "Wrong Boundary",
    "PC01": "Wrong Boundary",
    "PC02": "Wrong Boundary",
    "PC03": "Wrong Boundary",
    "F04": "Arithmetic Oracle Gap",
    "F05": "Arithmetic Oracle Gap",
    "F09": "Missing Persistence Check",
    "F10": "Missing Persistence Check",
    "F11": "Missing Persistence Check",
    "F12": "Missing Persistence Check",
    "PC04": "Missing Persistence Check",
    "F13": "Concurrency Blindness",
    "F14": "Concurrency Blindness",
    "F06": "Metamorphic Invariant Gap",
    "F15": "Metamorphic Invariant Gap",
    "F16": "Metamorphic Invariant Gap",
}

_PRIORITY_S0_CATEGORIES = (
    "Syntax / Extraction Error",
    "Hallucinated Endpoint",
    "Schema Key Hallucination",
    "S0 Runtime Assertion Failure",
)


def extract_called_endpoints(source_code: str) -> list[str]:
    """Extracts normalized API path strings from HTTP client calls in Python test code."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return []

    paths: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Attribute) and node.func.attr in _HTTP_METHODS):
            continue
        if not node.args:
            continue
        arg0 = node.args[0]
        raw_path: str | None = None
        if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
            raw_path = arg0.value
        elif isinstance(arg0, ast.JoinedStr) and arg0.values:
            parts: list[str] = []
            for v in arg0.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
                else:
                    parts.append("{param}")
            raw_path = "".join(parts)
        if raw_path and raw_path.startswith("/"):
            clean = raw_path.split("?", 1)[0]
            paths.append(clean)
    return paths


def find_hallucinated_endpoints(source_code: str, valid_paths: set[str]) -> list[str]:
    """Returns sorted unique called paths that do not match any valid OpenAPI route."""
    allowed = valid_paths | {"/health", "/readyz"}
    compiled = [_path_to_regex(p) for p in sorted(allowed)]
    called = extract_called_endpoints(source_code)
    hallucinated = {
        path for path in called if not any(rx.fullmatch(path) for rx in compiled)
    }
    return sorted(hallucinated)


def classify_run_failures(
    *,
    code: str,
    csr: float,
    passed_clean_s0: bool,
    s0_error_types: tuple[str, ...] | list[str],
    killed_fault_ids: list[str],
    target_fault_ids: tuple[str, ...] | list[str],
    status_only_tests: int,
    empty_tests: int,
    tautological_oracles: int,
    valid_paths: set[str],
) -> dict[str, Any]:
    """Decomposes a single test-generation run into actionable root-cause failure categories."""
    counts: Counter[str] = Counter()
    hallucinated: list[str] = []

    if csr == 0.0:
        counts["Syntax / Extraction Error"] += 1
    else:
        hallucinated = find_hallucinated_endpoints(code, valid_paths)
        if hallucinated:
            counts["Hallucinated Endpoint"] += len(hallucinated)

        if not passed_clean_s0:
            if any(err in _SCHEMA_KEY_ERRORS for err in s0_error_types):
                counts["Schema Key Hallucination"] += 1
            elif not hallucinated:
                counts["S0 Runtime Assertion Failure"] += 1

    missed_faults = [fid for fid in target_fault_ids if fid not in set(killed_fault_ids)]
    if passed_clean_s0 and missed_faults:
        smell_blindness = status_only_tests + empty_tests + tautological_oracles
        if smell_blindness > 0:
            counts["Status-Only Blindness"] += smell_blindness
        for fid in missed_faults:
            cat = FAULT_ROOT_CAUSE_MAP.get(fid, "Uncategorized Semantic Gap")
            counts[cat] += 1

    if not counts:
        primary = "None"
    else:
        s0_hit = next((c for c in _PRIORITY_S0_CATEGORIES if counts.get(c, 0) > 0), None)
        if s0_hit is not None:
            primary = s0_hit
        else:
            primary = max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]

    return {
        "primary_root_cause": primary,
        "counts_by_category": dict(sorted(counts.items())),
        "hallucinated_endpoints": hallucinated,
        "missed_faults": missed_faults,
    }


def aggregate_unit_taxonomy(run_taxonomies: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregates per-run failure taxonomies for a single (model, strategy) unit."""
    total_counts: Counter[str] = Counter()
    primary_counts: Counter[str] = Counter()
    hallucinated_all: set[str] = set()

    for rt in run_taxonomies:
        primary_counts[str(rt.get("primary_root_cause", "None"))] += 1
        for k, v in (rt.get("counts_by_category") or {}).items():
            total_counts[str(k)] += int(v)
        for ep in rt.get("hallucinated_endpoints") or []:
            hallucinated_all.add(str(ep))

    dominant = (
        max(
            ((k, v) for k, v in primary_counts.items() if k != "None"),
            key=lambda kv: (kv[1], kv[0]),
            default=("None", 0),
        )[0]
    )
    return {
        "dominant_root_cause": dominant,
        "counts_by_category": dict(sorted(total_counts.items())),
        "primary_run_distribution": dict(sorted(primary_counts.items())),
        "hallucinated_endpoints": sorted(hallucinated_all),
    }


def aggregate_cohort_taxonomy(unit_taxonomies: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Aggregates failure counts across all AI units in a benchmark cohort."""
    total_counts: Counter[str] = Counter()
    dominant_by_unit: dict[str, str] = {}
    for uid, tax in unit_taxonomies.items():
        dominant_by_unit[uid] = str(tax.get("dominant_root_cause", "None"))
        for k, v in (tax.get("counts_by_category") or {}).items():
            total_counts[str(k)] += int(v)

    grand_total = sum(total_counts.values())
    shares = {
        k: round(v / grand_total, 4) if grand_total > 0 else 0.0
        for k, v in sorted(total_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    }
    return {
        "total_failure_signals": grand_total,
        "counts_by_category": dict(sorted(total_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "share_by_category": shares,
        "dominant_by_unit": dominant_by_unit,
    }
