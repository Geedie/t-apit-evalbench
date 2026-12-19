"""Schemathesis property-based OpenAPI baseline against S_0 and semantic faults F01..F12."""

from __future__ import annotations

from dataclasses import dataclass

import schemathesis
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings

from sut.app.database import reset_and_seed_db
from sut.app.fault_flags import ALL_FAULT_IDS, fault_switchboard
from sut.app.main import create_app


@dataclass(frozen=True)
class SchemathesisBaselineReport:
    schema_checks_s0: int
    s0_failures: int
    semantic_faults_tested: int
    semantic_faults_caught_by_schema: int
    caught_fault_ids: list[str]


def run_schemathesis_baseline(
    *, max_examples_per_op: int = 5, fault_ids: tuple[str, ...] = ALL_FAULT_IDS
) -> SchemathesisBaselineReport:
    """
    Runs Schemathesis OpenAPI schema/status fuzzing on S_0 and fault variants.
    Demonstrates empirically that schema-valid 200 OK semantic faults evade schema fuzzing.
    """
    app = create_app()
    schema = schemathesis.openapi.from_asgi("/openapi.json", app)
    reset_and_seed_db()
    tok = TestClient(app).post(
        "/auth/token", json={"username": "alice", "password": "alice-pass"}
    ).json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {tok}"}

    def _run_once(fault_id: str | None) -> tuple[int, int]:
        reset_and_seed_db()
        checks = 0
        failures = 0
        with fault_switchboard.activate(fault_id):
            for endpoint_res in schema.get_all_operations():
                op = endpoint_res.ok()
                if op is None:
                    continue
                strategy = op.as_strategy()

                @given(case=strategy)
                @settings(
                    max_examples=max_examples_per_op,
                    derandomize=True,
                    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
                    deadline=None,
                )
                def _check(case) -> None:
                    nonlocal checks, failures
                    checks += 1
                    resp = case.call(headers=auth_headers)
                    try:
                        case.validate_response(resp)
                    except AssertionError:
                        failures += 1

                try:
                    _check()
                except Exception:
                    failures += 1
        return checks, failures

    s0_checks, s0_failures = _run_once(None)
    caught_ids: list[str] = []
    for fid in fault_ids:
        _, f_failures = _run_once(fid)
        if f_failures > s0_failures:
            caught_ids.append(fid)

    return SchemathesisBaselineReport(
        schema_checks_s0=s0_checks,
        s0_failures=s0_failures,
        semantic_faults_tested=len(fault_ids),
        semantic_faults_caught_by_schema=len(caught_ids),
        caught_fault_ids=caught_ids,
    )
