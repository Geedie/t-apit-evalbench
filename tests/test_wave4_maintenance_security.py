"""Wave 4 tests for continuous spec-drift detection, security hardening, and readiness probes."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from evalbench.spec_drift import (
    check_sut_drift,
    diff_contracts,
    find_uncovered_operations,
)
from sut.app.main import _resolve_jwt_secret, create_app


def test_health_readyz_and_security_headers() -> None:
    client = TestClient(create_app())

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["service"] == "order-inventory-sut"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert health.headers["cache-control"] == "no-store"

    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert ready.json()["database"] == "ok"


def test_production_jwt_secret_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVALBENCH_ENV", "production")
    monkeypatch.delenv("EVALBENCH_JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="EVALBENCH_JWT_SECRET"):
        _resolve_jwt_secret()

    monkeypatch.setenv("EVALBENCH_JWT_SECRET", "too-short")
    with pytest.raises(RuntimeError, match="EVALBENCH_JWT_SECRET"):
        _resolve_jwt_secret()

    long_secret = "x" * 32
    monkeypatch.setenv("EVALBENCH_JWT_SECRET", long_secret)
    assert _resolve_jwt_secret() == long_secret


def test_check_sut_drift_aligned_for_both_suts(tmp_path: Path) -> None:
    for sut_name in ("order_inventory", "petclinic"):
        out_dir = tmp_path / sut_name
        code, report = check_sut_drift(sut_name, output_dir=out_dir, enforce_gate=True)
        assert code == 0
        assert report["has_drift"] is False
        assert report["uncovered_operations"] == []
        assert (out_dir / "spec_drift_report.json").exists()
        assert (out_dir / "spec_drift_report.md").exists()


def test_diff_contracts_and_uncovered_detection(tmp_path: Path) -> None:
    baseline = {
        "GET /items": {"request_required": [], "response_codes": ["200"]},
        "DELETE /items/{id}": {"request_required": [], "response_codes": ["204"]},
    }
    current = {
        "GET /items": {"request_required": ["tenant_id"], "response_codes": ["200"]},
        "POST /items": {"request_required": ["name"], "response_codes": ["201"]},
    }
    diff = diff_contracts(baseline, current)
    assert diff["added_operations"] == ["POST /items"]
    assert diff["removed_operations"] == ["DELETE /items/{id}"]
    assert "GET /items" in diff["changed_operations"]
    assert len(diff["breaking_changes"]) == 2

    test_file = tmp_path / "test_partial.py"
    test_file.write_text('def test_get(client):\n    client.get("/items")\n', encoding="utf-8")
    uncovered = find_uncovered_operations(current, [test_file])
    assert uncovered == ["POST /items"]


def test_cli_check_drift_e2e(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "evalbench.cli",
            "check-drift",
            "--sut",
            "order_inventory",
            "--enforce-gate",
            "--output",
            str(tmp_path),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "spec_drift_report.json").exists()
