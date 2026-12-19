"""Tests verifying T-APIT/OES fault-detection sensitivity on external PetClinic domain."""

from __future__ import annotations

from fastapi.testclient import TestClient

from metrics.oracle_analyzer import compute_oes
from sut.external_petclinic.app import create_petclinic_app


def _run_petclinic_oracle_suite(active_fault: str | None) -> list[str]:
    client = TestClient(create_petclinic_app(active_fault=active_fault))
    owner = client.post("/api/owners", json={"name": "Dr. Minh", "city": "HCMC"}).json()
    failures: list[str] = []

    if client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Milo", "microchip": "MC-001", "birth_date": "2024-01-10", "age_years": -1},
    ).status_code != 422:
        failures.append("PC01")

    client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Milo", "microchip": "MC-001", "birth_date": "2024-01-10", "age_years": 2},
    )
    if client.post(
        "/api/pets",
        json={"owner_id": owner["id"], "name": "Luna", "microchip": "MC-001", "birth_date": "2024-01-10", "age_years": 1},
    ).status_code != 409:
        failures.append("PC02")

    if client.post(
        "/api/visits",
        json={"pet_id": 1, "visit_date": "2023-12-01", "description": "Early check"},
    ).status_code != 400:
        failures.append("PC03")

    client.post(
        "/api/visits",
        json={"pet_id": 1, "visit_date": "2024-06-01", "description": "Vaccination"},
    )
    if len(client.get("/api/pets/1/visits").json()) != 1:
        failures.append("PC04")

    return failures


def test_petclinic_external_validity_kills_all_4_faults() -> None:
    assert _run_petclinic_oracle_suite(None) == []
    killed: list[str] = []
    for fid in ("PC01", "PC02", "PC03", "PC04"):
        if fid in _run_petclinic_oracle_suite(fid):
            killed.append(fid)
    oes = compute_oes(
        passed_clean_s0=True,
        killed_fault_ids=killed,
        total_faults=4,
        trivial_oracle_ratio=0.0,
    )
    assert oes.oes == 1.0
