"""Verifies all 16 controlled semantic faults (F01..F16) are killed by Human Baseline."""

from __future__ import annotations

from pathlib import Path
import yaml

from harness.pytest_executor import execute_suite_against_benchmark
from sut.app.fault_flags import ALL_FAULT_IDS


def test_fault_catalog_has_all_16_faults() -> None:
    catalog_path = Path(__file__).resolve().parents[1] / "fault_catalog" / "catalog.yaml"
    data = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    ids = [f["id"] for f in data["faults"]]
    assert len(ids) == 16
    assert ids == list(ALL_FAULT_IDS)


def test_human_baseline_kills_all_16_semantic_faults() -> None:
    baseline_path = (
        Path(__file__).resolve().parents[1] / "sut" / "tests" / "test_human_baseline.py"
    )
    code = baseline_path.read_text(encoding="utf-8")
    res = execute_suite_against_benchmark(code, repetitions=2, fault_ids=ALL_FAULT_IDS)
    assert res.passed_clean_s0 is True, "Human baseline must pass 100% on clean S_0"
    assert res.nfr == 1.0, "Human baseline must have 0% flakiness"
    assert set(res.killed_fault_ids) == set(ALL_FAULT_IDS), (
        f"Missed faults: {set(ALL_FAULT_IDS) - set(res.killed_fault_ids)}"
    )
