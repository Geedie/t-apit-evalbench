"""Cross-project T-APIT & static quality certifier for TypeScript Playwright API suites."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import tree_sitter_typescript as tstypescript
from tree_sitter import Language, Node, Parser

from metrics.ast_stability import compute_s_jsd, compute_sce, _subtree_signature
from metrics.t_apit import TAPITUnitInput, compute_t_apit_abs, evaluate_quality_gate

TS_LANGUAGE = Language(tstypescript.language_typescript())

SECRET_PATTERNS = (
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{16,}"),
)

_TAUTOLOGY_MATCHERS = frozenset({"toBe", "toEqual", "toStrictEqual"})
_TEST_MEMBER_MODIFIERS = frozenset({"only", "fixme", "skip"})


@dataclass(frozen=True)
class TSFileAudit:
    dist: dict[str, float]
    loc: int
    test_blocks: int
    expect_calls: int
    empty_tests: int
    tautological_oracles: int
    status_only_tests: int
    hardcoded_secrets: int
    code_only_text: str


def _node_text(node: Node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")


def _strip_node_types(root: Node, src: bytes, node_types: set[str]) -> str:
    """Replaces specified Tree-sitter node spans (e.g. regex or comment) with spaces."""
    ranges: list[tuple[int, int]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in node_types:
            ranges.append((node.start_byte, node.end_byte))
            continue
        stack.extend(node.children)

    if not ranges:
        return src.decode("utf-8", errors="ignore")

    buf = bytearray(src)
    for start, end in ranges:
        for i in range(start, end):
            buf[i] = ord(" ")
    return buf.decode("utf-8", errors="ignore")


def _is_playwright_test_call(node: Node, src: bytes) -> bool:
    if node.type != "call_expression":
        return False
    fn = node.child_by_field_name("function")
    if fn is None:
        return False
    if fn.type == "identifier":
        return _node_text(fn, src) == "test"
    if fn.type == "member_expression":
        obj = fn.child_by_field_name("object")
        prop = fn.child_by_field_name("property")
        if obj is not None and prop is not None:
            return _node_text(obj, src) == "test" and _node_text(prop, src) in _TEST_MEMBER_MODIFIERS
    return False


def _named_args(call_node: Node) -> list[Node]:
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return []
    return [c for c in args_node.children if c.is_named]


def _inspect_test_callback(callback: Node, src: bytes) -> tuple[int, int, int, bool]:
    """Returns (expect_count, empty_inc, tautology_inc, is_status_only)."""
    expect_calls: list[Node] = []
    tautologies = 0
    status_only_checks: list[bool] = []

    stack = [callback]
    while stack:
        node = stack.pop()
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type == "identifier" and _node_text(fn, src) == "expect":
                expect_calls.append(node)
            elif fn is not None and fn.type == "member_expression":
                obj = fn.child_by_field_name("object")
                prop = fn.child_by_field_name("property")
                if (
                    obj is not None
                    and prop is not None
                    and obj.type == "call_expression"
                    and obj.child_by_field_name("function") is not None
                    and _node_text(obj.child_by_field_name("function"), src) == "expect"
                ):
                    matcher_name = _node_text(prop, src)
                    exp_args = _named_args(obj)
                    match_args = _named_args(node)
                    if matcher_name in _TAUTOLOGY_MATCHERS and exp_args and match_args:
                        left = re.sub(r"\s+", "", _node_text(exp_args[0], src))
                        right = re.sub(r"\s+", "", _node_text(match_args[0], src))
                        if left == right:
                            tautologies += 1
                    full_text = _node_text(node, src)
                    is_2xx_status = (
                        ".status()" in full_text
                        and bool(re.search(r"\b20[0-4]\b", full_text))
                        and not bool(re.search(r"\b4\d\d\b", full_text))
                    )
                    status_only_checks.append(is_2xx_status)
        stack.extend(node.children)

    exp_count = len(expect_calls)
    empty_inc = 1 if exp_count == 0 else 0
    is_status_only = exp_count > 0 and len(status_only_checks) == exp_count and all(status_only_checks)
    return exp_count, empty_inc, tautologies, is_status_only


def _analyze_ts_file(code: str, *, depth: int = 3) -> TSFileAudit:
    parser = Parser(TS_LANGUAGE)
    src = code.encode("utf-8")
    tree = parser.parse(src)

    counts: dict[str, int] = {}
    test_blocks = 0
    expect_calls = 0
    empty_tests = 0
    tautological_oracles = 0
    status_only_tests = 0

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.is_named:
            sig = _subtree_signature(node, src, depth)
            counts[sig] = counts.get(sig, 0) + 1
        if _is_playwright_test_call(node, src):
            test_blocks += 1
            args = _named_args(node)
            if args:
                exp_c, emp_c, taut_c, status_only = _inspect_test_callback(args[-1], src)
                expect_calls += exp_c
                empty_tests += emp_c
                tautological_oracles += taut_c
                if status_only:
                    status_only_tests += 1
        stack.extend(node.children)

    total = sum(counts.values()) or 1
    dist = {k: v / total for k, v in counts.items()}

    sanitized_text = _strip_node_types(tree.root_node, src, {"regex"})
    code_only_text = _strip_node_types(tree.root_node, src, {"comment"})
    secrets = sum(len(p.findall(sanitized_text)) for p in SECRET_PATTERNS)
    loc = len([ln for ln in code.splitlines() if ln.strip()])

    return TSFileAudit(
        dist=dist,
        loc=loc,
        test_blocks=test_blocks,
        expect_calls=expect_calls,
        empty_tests=empty_tests,
        tautological_oracles=tautological_oracles,
        status_only_tests=status_only_tests,
        hardcoded_secrets=secrets,
        code_only_text=code_only_text,
    )


_DEFAULT_INVARIANT_TOKENS: dict[str, list[str]] = {
    "stateful_zod_schema": ["Schema.parse"],
    "otel_traceparent": ["traceparent"],
    "spec_degradation_g5": ["no-business-rules", "UNKNOWN"],
    "owasp_bola_g6": ["BOLA"],
    "owasp_bopla_g6": ["BOPLA"],
    "owasp_bfla_g6": ["BFLA"],
    "mcp_hitl_and_injection_g7": ["POLICY_HITL_REQUIRED", "POLICY_PROMPT_INJECTION_BLOCKED"],
}


def certify_playwright_suite(
    suite_dir: Path,
    output_dir: Path,
    *,
    gates_summary_path: Path | None = None,
    invariants_config_path: Path | None = None,
) -> int:
    """Audits all .spec.ts files under suite_dir and emits unified_governance_report.{json,md}."""
    output_dir.mkdir(parents=True, exist_ok=True)
    spec_files = sorted(suite_dir.rglob("*.spec.ts"))
    if not spec_files:
        raise FileNotFoundError(f"No .spec.ts files found in {suite_dir}")

    per_file_reports: list[dict] = []
    dists: list[dict[str, float]] = []
    total_loc = 0
    total_secrets = 0
    total_empty = 0
    total_tautologies = 0
    total_status_only = 0

    all_code_only = ""
    for fpath in spec_files:
        code = fpath.read_text(encoding="utf-8")
        audit = _analyze_ts_file(code, depth=3)
        all_code_only += "\n" + audit.code_only_text
        total_loc += audit.loc
        dists.append(audit.dist)
        total_secrets += audit.hardcoded_secrets
        total_empty += audit.empty_tests
        total_tautologies += audit.tautological_oracles
        total_status_only += audit.status_only_tests

        per_file_reports.append(
            {
                "file": str(fpath.relative_to(suite_dir)),
                "loc": audit.loc,
                "test_blocks": audit.test_blocks,
                "expect_calls": audit.expect_calls,
                "empty_tests": audit.empty_tests,
                "tautological_oracles": audit.tautological_oracles,
                "status_only_tests": audit.status_only_tests,
                "hardcoded_secrets": audit.hardcoded_secrets,
            }
        )

    sce_vals = [compute_sce(p, q) for p, q in combinations(dists, 2)] or [1.0]
    jsd_vals = [compute_s_jsd(p, q) for p, q in combinations(dists, 2)] or [1.0]

    # Check domain/security/observability coverage invariants on comment-stripped AST text
    if invariants_config_path is not None and invariants_config_path.exists():
        inv_spec: dict[str, list[str]] = json.loads(
            invariants_config_path.read_text(encoding="utf-8")
        )
    else:
        inv_spec = _DEFAULT_INVARIANT_TOKENS

    invariants = {
        name: all(tok in all_code_only for tok in tokens)
        for name, tokens in inv_spec.items()
    }
    cov_ratio = sum(1 for v in invariants.values() if v) / max(1, len(invariants))
    total_blocks = sum(f["test_blocks"] for f in per_file_reports)
    trivial_blocks = total_empty + total_tautologies + total_status_only
    non_trivial_ratio = (
        0.0 if total_blocks == 0 else max(0.0, 1.0 - (trivial_blocks / total_blocks))
    )
    d_sc = round(cov_ratio, 4)
    d_so = round(0.5 * cov_ratio + 0.5 * non_trivial_ratio, 4)

    d_ev = 1.0
    nfr = 1.0
    runtime_gates_info: dict | None = None
    if gates_summary_path is not None and gates_summary_path.exists():
        gates_data = json.loads(gates_summary_path.read_text(encoding="utf-8"))
        gates_list = gates_data.get("gates", [])
        if gates_list:
            passed_count = sum(1 for g in gates_list if g.get("passed"))
            d_ev = round(passed_count / len(gates_list), 4)
            nfr = 1.0 if gates_data.get("all_passed") else d_ev
        runtime_gates_info = {
            "source": str(gates_summary_path),
            "all_passed": bool(gates_data.get("all_passed")),
            "gates_count": len(gates_list),
        }

    hygiene_ok = total_secrets == 0 and total_empty == 0 and total_tautologies == 0
    unit = TAPITUnitInput(
        unit_id="api-guard-qa-suite::playwright-ts",
        d_ev=d_ev,
        d_st=round(0.4 * (sum(jsd_vals) / len(jsd_vals)) + 0.6 * nfr, 4),
        d_so=d_so,
        d_sc=d_sc,
        d_hy=1.0 if hygiene_ok else 0.4,
        nfr=nfr,
        empty_tests=total_empty,
        tautological_oracles=total_tautologies,
        hardcoded_secrets=total_secrets,
    )
    t_abs = compute_t_apit_abs(unit)
    gate = evaluate_quality_gate(unit, t_abs)

    payload = {
        "schema_version": "1.0.0",
        "suite_dir": str(suite_dir),
        "spec_files_count": len(spec_files),
        "total_loc": total_loc,
        "structural_metrics": {
            "mean_ts_sce": round(sum(sce_vals) / len(sce_vals), 4),
            "mean_ts_s_jsd": round(sum(jsd_vals) / len(jsd_vals), 4),
        },
        "static_summary": {
            "empty_tests": total_empty,
            "tautological_oracles": total_tautologies,
            "status_only_tests": total_status_only,
            "hardcoded_secrets": total_secrets,
        },
        "invariants": invariants,
        "runtime_gates": runtime_gates_info,
        "t_apit_abs": t_abs,
        "quality_gate": {"passed": gate.passed, "violations": gate.violations},
        "files": per_file_reports,
    }
    (output_dir / "unified_governance_report.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )

    md = [
        "# Unified Cross-Project Governance Report (Generate -> Govern -> Certify)",
        "",
        f"- Audited Playwright TypeScript files: `{len(spec_files)}` (`{total_loc}` LOC)",
        f"- Unified `T-APIT_abs`: **{t_abs:.4f}** | Quality Gate: **{'PASS' if gate.passed else 'FAIL'}**",
        f"- Cross-file TypeScript AST `S_JSD`: `{payload['structural_metrics']['mean_ts_s_jsd']:.4f}`",
        f"- Static Hygiene: `empty={total_empty}`, `tautologies={total_tautologies}`, `status_only={total_status_only}`, `secrets={total_secrets}`",
        *(
            [
                f"- Runtime Gates (`{runtime_gates_info['source']}`): `all_passed={runtime_gates_info['all_passed']}` ({runtime_gates_info['gates_count']} gates)"
            ]
            if runtime_gates_info is not None
            else []
        ),
        "",
        "## Verified QA & Security Invariants",
        *[f"- `{k}`: {'PASS' if v else 'MISSING'}" for k, v in invariants.items()],
    ]
    (output_dir / "unified_governance_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return 0 if gate.passed else 1
