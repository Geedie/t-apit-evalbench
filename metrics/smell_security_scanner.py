"""Static AST & pattern scanner for API Test Smells, Oracle anti-patterns, and Secret Hygiene."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from dataclasses import dataclass

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),  # Hardcoded JWT
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{16,}"),                # Hardcoded Bearer token
    re.compile(r"(?i)(?:api_key|secret_key|password)\s*[:=]\s*[\"'][^\"']{6,}[\"']"),
    re.compile(r"AKIA[0-9A-Z]{16}"),                            # AWS Access Key ID
    re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
URL_PATTERN = re.compile(r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?")


@dataclass(frozen=True)
class ScanFinding:
    rule_id: str
    line: int
    message: str


@dataclass(frozen=True)
class StaticScanReport:
    total_tests: int
    empty_tests: int
    status_only_tests: int
    tautological_oracles: int
    assertion_roulette_tests: int
    hardcoded_secrets: int
    hardcoded_urls: int
    loc: int
    smell_density_per_100_loc: float
    hygiene_score: float
    findings: tuple[ScanFinding, ...] = ()


def _is_tautological_compare(node: ast.Compare) -> bool:
    if len(node.comparators) != 1:
        return False
    left_dump = ast.dump(node.left)
    right_dump = ast.dump(node.comparators[0])
    if left_dump == right_dump:
        return True
    # Tautological status code list: assert res.status_code in [200, 201, 400, 422, 500]
    if isinstance(node.ops[0], ast.In) and isinstance(node.comparators[0], (ast.List, ast.Tuple, ast.Set)):
        if len(node.comparators[0].elts) >= 4 and "status_code" in ast.unparse(node.left):
            return True
    return False


def _is_status_only_assert(stmt: ast.Assert) -> bool:
    text = ast.unparse(stmt.test)
    if "status_code" not in text:
        return False
    # Only flag naive 2xx status-only checks; 4xx negative-branch checks are valid semantic assertions
    return bool(re.search(r"\b20[0-4]\b", text)) and not bool(re.search(r"\b4\d\d\b", text))


def _has_pytest_or_unittest_assertion(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            fn = child.func
            if isinstance(fn, ast.Attribute):
                if fn.attr in {"raises", "warns", "deprecated_call"} or fn.attr.startswith("assert"):
                    return True
            elif isinstance(fn, ast.Name) and fn.id.startswith("assert"):
                return True
    return False


def _strip_comments_preserve_lines(source_code: str) -> str:
    """Replaces Python comment tokens with spaces while preserving line numbers."""
    lines = source_code.splitlines(keepends=True)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source_code).readline))
    except (tokenize.TokenError, IndentationError):
        return source_code

    char_lines = [list(ln) for ln in lines]
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            row = tok.start[0] - 1
            if 0 <= row < len(char_lines):
                for col in range(tok.start[1], min(tok.end[1], len(char_lines[row]))):
                    char_lines[row][col] = " "
    return "".join("".join(row) for row in char_lines)


def scan_test_suite(source_code: str) -> StaticScanReport:
    """Scans a Python pytest suite for empty tests, tautological oracles, smells, and secrets."""
    lines = [ln for ln in source_code.splitlines() if ln.strip()]
    loc = max(1, len(lines))

    code_no_comments = _strip_comments_preserve_lines(source_code)
    findings: list[ScanFinding] = []
    hardcoded_secrets = 0
    for lineno, line_text in enumerate(code_no_comments.splitlines(), start=1):
        for pat in SECRET_PATTERNS:
            matches = pat.findall(line_text)
            if matches:
                hardcoded_secrets += len(matches)
                findings.append(
                    ScanFinding("TAPIT-PY-SEC-001", lineno, "Hardcoded secret literal detected")
                )
    hardcoded_urls = len(URL_PATTERN.findall(code_no_comments))

    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return StaticScanReport(
            total_tests=0,
            empty_tests=0,
            status_only_tests=0,
            tautological_oracles=0,
            assertion_roulette_tests=0,
            hardcoded_secrets=hardcoded_secrets,
            hardcoded_urls=hardcoded_urls,
            loc=loc,
            smell_density_per_100_loc=100.0,
            hygiene_score=0.0,
            findings=tuple(findings),
        )

    total_tests = 0
    empty_tests = 0
    status_only_tests = 0
    tautological_oracles = 0
    assertion_roulette_tests = 0

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            total_tests += 1
            asserts = [n for n in ast.walk(node) if isinstance(n, ast.Assert)]
            if not asserts and not _has_pytest_or_unittest_assertion(node):
                empty_tests += 1
                findings.append(
                    ScanFinding("TAPIT-PY-SMELL-001", node.lineno, f"Empty test function '{node.name}'")
                )
                continue

            if asserts and all(_is_status_only_assert(a) for a in asserts):
                status_only_tests += 1
                findings.append(
                    ScanFinding("TAPIT-PY-SMELL-003", asserts[0].lineno, f"Status-only test '{node.name}'")
                )

            for a in asserts:
                if isinstance(a.test, ast.Constant) and a.test.value is True:
                    tautological_oracles += 1
                    findings.append(
                        ScanFinding("TAPIT-PY-SMELL-002", a.lineno, "Tautological assertion 'assert True'")
                    )
                elif isinstance(a.test, ast.Compare) and _is_tautological_compare(a.test):
                    tautological_oracles += 1
                    findings.append(
                        ScanFinding("TAPIT-PY-SMELL-002", a.lineno, "Tautological comparison assertion")
                    )

            unmessaged_asserts = [a for a in asserts if a.msg is None]
            if len(unmessaged_asserts) > 3:
                assertion_roulette_tests += 1

    weighted_smells = (
        empty_tests * 2.0
        + tautological_oracles * 2.0
        + assertion_roulette_tests * 1.0
        + hardcoded_secrets * 3.0
        + hardcoded_urls * 1.0
    )
    smell_density = (weighted_smells / loc) * 100.0
    hygiene_score = max(0.0, min(1.0, 1.0 - (smell_density / 25.0)))
    if hardcoded_secrets > 0:
        hygiene_score = min(hygiene_score, 0.4)

    return StaticScanReport(
        total_tests=total_tests,
        empty_tests=empty_tests,
        status_only_tests=status_only_tests,
        tautological_oracles=tautological_oracles,
        assertion_roulette_tests=assertion_roulette_tests,
        hardcoded_secrets=hardcoded_secrets,
        hardcoded_urls=hardcoded_urls,
        loc=loc,
        smell_density_per_100_loc=round(smell_density, 3),
        hygiene_score=round(hygiene_score, 4),
        findings=tuple(findings),
    )
