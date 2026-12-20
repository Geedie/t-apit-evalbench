"""Schemathesis property-based OpenAPI baseline against S_0 and semantic faults F01..F12."""

from __future__ import annotations

from dataclasses import dataclass

import schemathesis
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings

from sut.app.database import reset_and_seed_db
from sut.app.fault_flags import ALL_FAULT_IDS, fault_switchboard
from sut.registry import get_sut_target


@dataclass(frozen=True)
class SchemathesisBaselineReport:
    schema_checks_s0: int
    s0_failures: int
    semantic_faults_tested: int
    semantic_faults_caught_by_schema: int
    caught_fault_ids: list[str]


def run_schemathesis_baseline(
    *,
    max_examples_per_op: int = 5,
    fault_ids: tuple[str, ...] | None = None,
    sut_name: str = "order_inventory",
) -> SchemathesisBaselineReport:
    """
    Runs Schemathesis OpenAPI schema/status fuzzing on S_0 and fault variants.
    Demonstrates empirically that schema-valid 200 OK semantic faults evade schema fuzzing.
    """
    sut_target = get_sut_target(sut_name)
    effective_faults = fault_ids if fault_ids is not None else sut_target.fault_ids
    app = sut_target.create_app_fn(None)
    schema = schemathesis.openapi.from_asgi("/openapi.json", app)
    auth_headers: dict[str, str] = {}
    if sut_target.needs_db_reset:
        reset_and_seed_db()
        tok = TestClient(app).post(
            "/auth/token", json={"username": "alice", "password": "alice-pass"}
        ).json()["access_token"]
        auth_headers = {"Authorization": f"Bearer {tok}"}

    def _run_once(fault_id: str | None) -> tuple[int, int]:
        if sut_target.needs_db_reset:
            reset_and_seed_db()
        else:
            schema_app = sut_target.create_app_fn(fault_id)
            local_schema = schemathesis.openapi.from_asgi("/openapi.json", schema_app)
        active_schema = schema if sut_target.needs_db_reset else local_schema
        checks = 0
        failures = 0
        ctx = fault_switchboard.activate(fault_id) if sut_target.needs_db_reset else None
        if ctx is not None:
            ctx.__enter__()
        try:
            for endpoint_res in active_schema.get_all_operations():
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
        finally:
            if ctx is not None:
                ctx.__exit__(None, None, None)
        return checks, failures

    s0_checks, s0_failures = _run_once(None)
    caught_ids: list[str] = []
    for fid in effective_faults:
        _, f_failures = _run_once(fid)
        if f_failures > s0_failures:
            caught_ids.append(fid)

    return SchemathesisBaselineReport(
        schema_checks_s0=s0_checks,
        s0_failures=s0_failures,
        semantic_faults_tested=len(effective_faults),
        semantic_faults_caught_by_schema=len(caught_ids),
        caught_fault_ids=caught_ids,
    )
