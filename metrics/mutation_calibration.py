"""AST-based service mutation testing & OES calibration (with optional mutmut support)."""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any

import numpy as np
from scipy import stats

from harness.pytest_executor import _run_inprocess_once
from sut.app import services as sut_services
from sut.registry import get_sut_target

_TARGET_FUNCTIONS: frozenset[str] = frozenset(
    {
        "list_products",
        "create_product",
        "get_product",
        "delete_product",
        "apply_coupon",
        "create_order",
        "get_order",
        "cancel_order",
    }
)


@dataclass(frozen=True)
class ASTMutant:
    mutant_id: str
    function_name: str
    lineno: int
    operator: str
    description: str
    mutated_source: str


@dataclass(frozen=True)
class MutationScoreResult:
    backend: str
    passed_clean_s0: bool
    killed_mutants: int
    total_mutants: int
    mutation_score: float
    killed_mutant_ids: list[str]


def check_mutmut_available() -> dict[str, Any]:
    """Reports whether native mutmut CLI is usable (POSIX) or using cross-platform AST mutator."""
    available = sys.platform != "win32" and shutil.which("mutmut") is not None
    return {
        "available": available,
        "backend": "mutmut" if available else "ast_mutator",
        "detail": (
            "mutmut CLI detected"
            if available
            else "mutmut unavailable on current host; using deterministic cross-platform AST mutator"
        ),
    }


def _contains_fault_switchboard(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id == "fault_switchboard":
            return True
    return False


def _collect_candidates(fn_node: ast.FunctionDef) -> list[tuple[int, int, str, str, Any]]:
    """Returns (lineno, col_offset, operator_name, description, new_op_cls) for valid sites."""
    sites: list[tuple[int, int, str, str, Any]] = []

    def _visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and _contains_fault_switchboard(node.test):
            # Never mutate fault_switchboard branches so mutants stay independent of F01..F16
            for stmt in node.orelse:
                _visit(stmt)
            return

        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            op = node.ops[0]
            swap_map: dict[type[ast.cmpop], tuple[type[ast.cmpop], str]] = {
                ast.Lt: (ast.LtE, "< -> <="),
                ast.LtE: (ast.Lt, "<= -> <"),
                ast.Gt: (ast.GtE, "> -> >="),
                ast.GtE: (ast.Gt, ">= -> >"),
                ast.Eq: (ast.NotEq, "== -> !="),
                ast.NotEq: (ast.Eq, "!= -> =="),
            }
            if type(op) in swap_map:
                new_cls, desc = swap_map[type(op)]
                sites.append((node.lineno, node.col_offset, "CompareSwap", desc, new_cls))
        elif isinstance(node, ast.BinOp):
            bin_map: dict[type[ast.operator], tuple[type[ast.operator], str]] = {
                ast.Add: (ast.Sub, "+ -> -"),
                ast.Sub: (ast.Add, "- -> +"),
                ast.Mult: (ast.Div, "* -> /"),
            }
            if type(node.op) in bin_map:
                new_cls, desc = bin_map[type(node.op)]
                sites.append((node.lineno, node.col_offset, "BinOpSwap", desc, new_cls))
        elif isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                sites.append((node.lineno, node.col_offset, "BoolOpSwap", "and -> or", ast.Or))
            elif isinstance(node.op, ast.Or):
                sites.append((node.lineno, node.col_offset, "BoolOpSwap", "or -> and", ast.And))

        for child in ast.iter_child_nodes(node):
            _visit(child)

    _visit(fn_node)
    return sites


def _apply_site_mutation(
    tree: ast.Module,
    target_fn: str,
    lineno: int,
    col_offset: int,
    operator: str,
    new_cls: Any,
) -> ast.Module:
    mutated_tree = copy.deepcopy(tree)
    for node in mutated_tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == target_fn:
            for sub in ast.walk(node):
                if getattr(sub, "lineno", None) == lineno and getattr(sub, "col_offset", None) == col_offset:
                    if operator == "CompareSwap" and isinstance(sub, ast.Compare):
                        sub.ops[0] = new_cls()
                        return mutated_tree
                    if operator == "BinOpSwap" and isinstance(sub, ast.BinOp):
                        sub.op = new_cls()
                        return mutated_tree
                    if operator == "BoolOpSwap" and isinstance(sub, ast.BoolOp):
                        sub.op = new_cls()
                        return mutated_tree
    return mutated_tree


def generate_service_mutants(
    source_code: str | None = None,
    max_mutants: int = 12,
) -> list[ASTMutant]:
    """Generates stratified AST mutants on sut/app/services.py outside fault_switchboard branches."""
    if source_code is None:
        services_path = Path(__file__).resolve().parents[1] / "sut" / "app" / "services.py"
        source_code = services_path.read_text(encoding="utf-8")

    tree = ast.parse(source_code)
    buckets: dict[str, list[tuple[str, int, int, str, str, Any]]] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in _TARGET_FUNCTIONS:
            fn_sites = _collect_candidates(node)
            if fn_sites:
                buckets[node.name] = [
                    (node.name, ln, col, op, desc, cls) for (ln, col, op, desc, cls) in fn_sites
                ]

    selected: list[tuple[str, int, int, str, str, Any]] = []
    fn_names = sorted(buckets.keys())
    idx = 0
    while len(selected) < max_mutants and fn_names:
        progressed = False
        for fn_name in fn_names:
            items = buckets[fn_name]
            if idx < len(items):
                selected.append(items[idx])
                progressed = True
                if len(selected) >= max_mutants:
                    break
        if not progressed:
            break
        idx += 1

    mutants: list[ASTMutant] = []
    for m_idx, (fn_name, ln, col, op, desc, new_cls) in enumerate(selected, start=1):
        mut_tree = _apply_site_mutation(tree, fn_name, ln, col, op, new_cls)
        ast.fix_missing_locations(mut_tree)
        mut_src = ast.unparse(mut_tree)
        mutants.append(
            ASTMutant(
                mutant_id=f"M{m_idx:02d}",
                function_name=fn_name,
                lineno=ln,
                operator=op,
                description=f"{fn_name}:L{ln} ({desc})",
                mutated_source=mut_src,
            )
        )
    return mutants


def evaluate_suite_mutation_score(
    test_code: str,
    *,
    mutants: list[ASTMutant] | None = None,
    sut_name: str = "order_inventory",
) -> MutationScoreResult:
    """Evaluates test_code against AST mutants of sut.app.services in-process."""
    active_mutants = mutants if mutants is not None else generate_service_mutants()
    if not active_mutants:
        return MutationScoreResult("ast_mutator", True, 0, 0, 0.0, [])

    target = get_sut_target(sut_name)
    with tempfile.TemporaryDirectory(prefix="eval_mut_") as tmpdir:
        test_file = Path(tmpdir) / "test_mutation_candidate.py"
        test_file.write_text(test_code, encoding="utf-8")

        try:
            s0_ok, _, _, _ = _run_inprocess_once(
                test_file, fault_id=None, measure_cov=False, target=target
            )
        except Exception:
            s0_ok = False

        if not s0_ok:
            return MutationScoreResult(
                backend="ast_mutator",
                passed_clean_s0=False,
                killed_mutants=0,
                total_mutants=len(active_mutants),
                mutation_score=0.0,
                killed_mutant_ids=[],
            )

        killed_ids: list[str] = []
        for mut in active_mutants:
            orig_fn = getattr(sut_services, mut.function_name)
            ns: dict[str, Any] = {}
            try:
                exec(compile(mut.mutated_source, f"<mutant:{mut.mutant_id}>", "exec"), ns)  # noqa: S102
                mutated_fn = ns[mut.function_name]
                setattr(sut_services, mut.function_name, mutated_fn)
                passed_m, _, _, _ = _run_inprocess_once(
                    test_file, fault_id=None, measure_cov=False, target=target
                )
            except Exception:
                passed_m = False
            finally:
                setattr(sut_services, mut.function_name, orig_fn)

            if not passed_m:
                killed_ids.append(mut.mutant_id)

    total = len(active_mutants)
    return MutationScoreResult(
        backend="ast_mutator",
        passed_clean_s0=True,
        killed_mutants=len(killed_ids),
        total_mutants=total,
        mutation_score=round(len(killed_ids) / total, 4),
        killed_mutant_ids=killed_ids,
    )


def _safe_corr(fn, x: list[float], y: list[float]) -> tuple[float, float]:
    if len(x) < 2 or len(x) != len(y) or len(set(x)) <= 1 or len(set(y)) <= 1:
        return 0.0, 1.0
    res = fn(x, y)
    return round(float(res[0]), 4), round(float(res[1]), 6)


def calibrate_oes_with_mutation(
    pairs: list[tuple[str, float, float]],
) -> dict[str, Any]:
    """Computes Pearson r, Spearman rho, Kendall tau, and MAE between OES and AST mutation scores."""
    mutmut_info = check_mutmut_available()
    if not pairs:
        return {
            "backend": mutmut_info["backend"],
            "mutmut_available": mutmut_info["available"],
            "sample_size": 0,
            "pearson_r": 0.0,
            "spearman_rho": 0.0,
            "kendall_tau": 0.0,
            "mae": 0.0,
            "mean_bias": 0.0,
            "is_calibrated": False,
            "per_unit": [],
        }

    oes_vals = [float(o) for _, o, _ in pairs]
    mut_vals = [float(m) for _, _, m in pairs]

    r_val, r_p = _safe_corr(stats.pearsonr, oes_vals, mut_vals)
    rho_val, rho_p = _safe_corr(stats.spearmanr, oes_vals, mut_vals)
    tau_val, tau_p = _safe_corr(stats.kendalltau, oes_vals, mut_vals)

    diffs = [o - m for o, m in zip(oes_vals, mut_vals, strict=True)]
    mae = round(float(np.mean(np.abs(diffs))), 4)
    bias = round(float(np.mean(diffs)), 4)

    return {
        "backend": mutmut_info["backend"],
        "mutmut_available": mutmut_info["available"],
        "sample_size": len(pairs),
        "pearson_r": r_val,
        "pearson_p": r_p,
        "spearman_rho": rho_val,
        "spearman_p": rho_p,
        "kendall_tau": tau_val,
        "kendall_p": tau_p,
        "mae": mae,
        "mean_bias": bias,
        "is_calibrated": bool(len(pairs) >= 3 and rho_val >= 0.75 and mae <= 0.30),
        "per_unit": [
            {
                "unit_id": uid,
                "oes": round(o, 4),
                "mutation_score": round(m, 4),
                "delta_oes_minus_mutation": round(o - m, 4),
            }
            for uid, o, m in pairs
        ],
    }
