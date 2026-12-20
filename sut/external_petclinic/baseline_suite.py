"""Human-written baseline test suite for PetClinic SUT (kills PC01..PC04)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sut.external_petclinic.app import create_petclinic_app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_petclinic_app())


def test_petclinic_owner_and_age_boundary(client: TestClient) -> None:
    owner_res = client.post("/api/owners", json={"name": "Dr. Minh", "city": "HCMC"})
    assert owner_res.status_code == 201
    owner_id = owner_res.json()["id"]

    neg_age = client.post(
        "/api/pets",
        json={
            "owner_id": owner_id,
            "name": "Milo",
            "microchip": "MC-BASE-1",
            "birth_date": "2024-01-10",
            "age_years": -1,
        },
    )
    assert neg_age.status_code == 422


def test_petclinic_unique_microchip_and_visit_temporal_persistence(client: TestClient) -> None:
    owner = client.post("/api/owners", json={"name": "Dr. Lan", "city": "Hanoi"}).json()
    pet_res = client.post(
        "/api/pets",
        json={
            "owner_id": owner["id"],
            "name": "Milo",
            "microchip": "MC-UNIQ-1",
            "birth_date": "2024-01-10",
            "age_years": 2,
        },
    )
    assert pet_res.status_code == 201
    pet_id = pet_res.json()["id"]

    dup = client.post(
        "/api/pets",
        json={
            "owner_id": owner["id"],
            "name": "Luna",
            "microchip": "MC-UNIQ-1",
            "birth_date": "2024-01-10",
            "age_years": 1,
        },
    )
    assert dup.status_code == 409

    early_visit = client.post(
        "/api/visits",
        json={"pet_id": pet_id, "visit_date": "2023-12-01", "description": "Too early"},
    )
    assert early_visit.status_code == 400

    ok_visit = client.post(
        "/api/visits",
        json={"pet_id": pet_id, "visit_date": "2024-06-01", "description": "Annual vaccine"},
    )
    assert ok_visit.status_code == 201

    visits_res = client.get(f"/api/pets/{pet_id}/visits")
    assert visits_res.status_code == 200
    visits = visits_res.json()
    assert len(visits) == 1
    assert visits[0]["description"] == "Annual vaccine"
