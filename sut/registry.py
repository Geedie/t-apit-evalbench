"""Pluggable SUT target registry for T-APIT EvalBench."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import FastAPI

from sut.app.fault_flags import ALL_FAULT_IDS
from sut.app.main import create_app
from sut.external_petclinic.app import create_petclinic_app

_REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class SUTTarget:
    name: str
    fault_ids: tuple[str, ...]
    baseline_test_path: Path
    coverage_source: str
    coverage_file_markers: tuple[str, ...]
    needs_db_reset: bool
    create_app_fn: Callable[[str | None], FastAPI]
    domain_rule_tokens: tuple[str, ...] = ()


def get_sut_target(name: str = "order_inventory") -> SUTTarget:
    """Returns SUT configuration and app factory for the requested benchmark target."""
    if name == "order_inventory":
        return SUTTarget(
            name="order_inventory",
            fault_ids=ALL_FAULT_IDS,
            baseline_test_path=_REPO_ROOT / "sut" / "tests" / "test_human_baseline.py",
            coverage_source="sut/app",
            coverage_file_markers=("services.py", "main.py"),
            needs_db_reset=True,
            create_app_fn=lambda _fault_id: create_app(),
            domain_rule_tokens=(
                "stock_available",
                "limit",
                "BOUNDARY50",
                "order_total",
                "final_price",
                "sort_by=price",
                "EXPIRED20",
                "cancel",
                "Idempotency-Key",
                "min_price",
                "max_price",
                "ThreadPoolExecutor",
            ),
        )
    if name == "petclinic":
        return SUTTarget(
            name="petclinic",
            fault_ids=("PC01", "PC02", "PC03", "PC04"),
            baseline_test_path=_REPO_ROOT / "sut" / "external_petclinic" / "baseline_suite.py",
            coverage_source="sut/external_petclinic",
            coverage_file_markers=("app.py",),
            needs_db_reset=False,
            create_app_fn=lambda fault_id: create_petclinic_app(active_fault=fault_id),
            domain_rule_tokens=(
                "age_years",
                "microchip",
                "visit_date",
                "409",
                "422",
                "/api/pets",
                "/api/visits",
            ),
        )
    raise ValueError(f"Unsupported SUT target '{name}'. Expected 'order_inventory' or 'petclinic'.")
