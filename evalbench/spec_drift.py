"""Continuous OpenAPI spec-vs-test drift detection for T-APIT EvalBench."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sut.registry import get_sut_target

_META_PATHS = frozenset(
    {"/health", "/readyz", "/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"}
)
_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})


def extract_openapi_contract(spec: dict) -> dict[str, dict[str, list[str]]]:
    """Extracts a normalized operation contract map from an OpenAPI 3.x specification."""
    schemas = spec.get("components", {}).get("schemas", {})
    contract: dict[str, dict[str, list[str]]] = {}

    for path_str, methods in sorted(spec.get("paths", {}).items()):
        if path_str in _META_PATHS or not isinstance(methods, dict):
            continue
        for method, op in sorted(methods.items()):
            if method.lower() not in _HTTP_METHODS or not isinstance(op, dict):
                continue
            req_schema = (
                op.get("requestBody", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {})
            )
            if isinstance(req_schema, dict):
                ref = req_schema.get("$ref")
                if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                    req_schema = schemas.get(ref.rsplit("/", 1)[-1], {})
            required_fields = (
                sorted(str(f) for f in req_schema.get("required", []))
                if isinstance(req_schema, dict)
                else []
            )
            response_codes = sorted(str(code) for code in op.get("responses", {}).keys())
            contract[f"{method.upper()} {path_str}"] = {
                "request_required": required_fields,
                "response_codes": response_codes,
            }
    return contract


def diff_contracts(
    baseline: dict[str, dict[str, list[str]]],
    current: dict[str, dict[str, list[str]]],
) -> dict[str, Any]:
    """Computes added, removed, changed, and breaking contract differences."""
    baseline_keys = set(baseline)
    current_keys = set(current)
    added = sorted(current_keys - baseline_keys)
    removed = sorted(baseline_keys - current_keys)

    changed: dict[str, dict[str, list[str]]] = {}
    breaking_changes: list[str] = [f"Removed operation: {op}" for op in removed]

    for op in sorted(baseline_keys & current_keys):
        b_req = set(baseline[op].get("request_required", []))
        c_req = set(current[op].get("request_required", []))
        b_res = set(baseline[op].get("response_codes", []))
        c_res = set(current[op].get("response_codes", []))

        added_req = sorted(c_req - b_req)
        removed_req = sorted(b_req - c_req)
        added_res = sorted(c_res - b_res)
        removed_res = sorted(b_res - c_res)

        if added_req or removed_req or added_res or removed_res:
            changed[op] = {
                "added_required_fields": added_req,
                "removed_required_fields": removed_req,
                "added_responses": added_res,
                "removed_responses": removed_res,
            }
        if added_req:
            breaking_changes.append(f"{op}: newly required request fields {added_req}")
        removed_2xx = [c for c in removed_res if c.startswith("2")]
        if removed_2xx:
            breaking_changes.append(f"{op}: removed 2xx response codes {removed_2xx}")

    return {
        "added_operations": added,
        "removed_operations": removed,
        "changed_operations": changed,
        "breaking_changes": breaking_changes,
    }


def _path_to_regex(api_path: str) -> re.Pattern[str]:
    parts = re.split(r"(\{[^}]+\})", api_path)
    pattern_parts = [
        r"(?:[^/\s\"'?{}]+|\{[^}]+\})" if part.startswith("{") and part.endswith("}") else re.escape(part)
        for part in parts
    ]
    return re.compile("".join(pattern_parts) + r"(?=[\"'?\s]|$)")


def find_uncovered_operations(
    current_ops: dict[str, dict[str, list[str]]],
    suite_files: list[Path],
) -> list[str]:
    """Returns operations from current_ops not referenced by any test file in suite_files."""
    file_texts = [p.read_text(encoding="utf-8") for p in suite_files if p.exists()]
    uncovered: list[str] = []

    for op_key in sorted(current_ops):
        method, api_path = op_key.split(" ", 1)
        path_re = _path_to_regex(api_path)
        method_re = re.compile(rf"\b{method.lower()}\b", re.IGNORECASE)
        if not any(path_re.search(txt) and method_re.search(txt) for txt in file_texts):
            uncovered.append(op_key)
    return uncovered


def check_sut_drift(
    sut_name: str,
    *,
    baseline_path: Path | None = None,
    suite_dir: Path | None = None,
    output_dir: Path | None = None,
    update_baseline: bool = False,
    enforce_gate: bool = False,
) -> tuple[int, dict[str, object]]:
    """Compares live SUT OpenAPI contract against baseline snapshot and test suite coverage."""
    repo_root = Path(__file__).resolve().parents[1]
    sut_target = get_sut_target(sut_name)
    resolved_baseline = (
        baseline_path
        if baseline_path is not None
        else repo_root / "sut" / "openapi_snapshots" / f"{sut_name}.json"
    )
    suite_files = (
        [sut_target.baseline_test_path]
        if suite_dir is None
        else sorted(suite_dir.rglob("*.py"))
    )

    spec = sut_target.create_app_fn(None).openapi()
    current_contract = extract_openapi_contract(spec)

    if update_baseline:
        resolved_baseline.parent.mkdir(parents=True, exist_ok=True)
        resolved_baseline.write_text(
            json.dumps(current_contract, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        baseline_contract = current_contract
    else:
        if not resolved_baseline.exists():
            raise FileNotFoundError(
                f"OpenAPI baseline snapshot not found: {resolved_baseline}. "
                "Run with --update-baseline to create it."
            )
        baseline_contract = json.loads(resolved_baseline.read_text(encoding="utf-8"))

    spec_diff = diff_contracts(baseline_contract, current_contract)
    uncovered = find_uncovered_operations(current_contract, suite_files)
    has_drift = bool(
        spec_diff["added_operations"]
        or spec_diff["removed_operations"]
        or spec_diff["changed_operations"]
        or uncovered
    )

    report: dict[str, object] = {
        "schema_version": "1.0.0",
        "sut_target": sut_name,
        "baseline_path": str(resolved_baseline),
        "total_operations": len(current_contract),
        "spec_diff": spec_diff,
        "uncovered_operations": uncovered,
        "has_drift": has_drift,
        "baseline_updated": update_baseline,
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "spec_drift_report.json").write_text(
            json.dumps(report, indent=2) + "\n",
            encoding="utf-8",
        )
        md_lines = [
            f"# Spec-Test Drift Report (`{sut_name}`)",
            "",
            f"- **Total Operations:** {len(current_contract)}",
            f"- **Added Operations:** {len(spec_diff['added_operations'])}",
            f"- **Removed Operations:** {len(spec_diff['removed_operations'])}",
            f"- **Changed Operations:** {len(spec_diff['changed_operations'])}",
            f"- **Uncovered Operations:** {len(uncovered)}",
            f"- **Status:** {'DRIFT DETECTED' if has_drift else 'ALIGNED'}",
        ]
        (output_dir / "spec_drift_report.md").write_text(
            "\n".join(md_lines) + "\n",
            encoding="utf-8",
        )

    exit_code = 1 if (enforce_gate and has_drift) else 0
    return exit_code, report
