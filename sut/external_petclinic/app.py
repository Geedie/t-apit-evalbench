"""Compact PetClinic REST API (FastAPI + OpenAPI 3.1) with 4 controlled semantic faults."""

from __future__ import annotations

from datetime import date
import os
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from sut.app.coverage_middleware import CoverageTrackingMiddleware, EndpointCoverageTracker


class OwnerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    city: str = Field(min_length=1, max_length=80)


class PetCreate(BaseModel):
    owner_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=80)
    microchip: str = Field(min_length=3, max_length=32)
    birth_date: date
    age_years: int


class VisitCreate(BaseModel):
    pet_id: int = Field(ge=1)
    visit_date: date
    description: str = Field(min_length=1, max_length=200)


def create_petclinic_app(*, active_fault: str | None = None) -> FastAPI:
    resolved_fault = active_fault if active_fault is not None else os.getenv("EVALBENCH_ACTIVE_FAULT")
    app = FastAPI(title="PetClinic External-Validity API", version="1.0.0")
    tracker = EndpointCoverageTracker(
        target_operations={
            ("POST", "/api/owners"),
            ("POST", "/api/pets"),
            ("POST", "/api/visits"),
            ("GET", "/api/pets/{pet_id}/visits"),
        }
    )
    app.state.coverage_tracker = tracker
    app.add_middleware(CoverageTrackingMiddleware, tracker=tracker)
    owners: dict[int, dict] = {}
    pets: dict[int, dict] = {}
    visits: dict[int, list[dict]] = {}
    seq = {"owner": 0, "pet": 0}

    @app.post("/api/owners", status_code=201)
    def create_owner(payload: OwnerCreate) -> dict:
        seq["owner"] += 1
        owner_id = seq["owner"]
        rec = {"id": owner_id, "name": payload.name, "city": payload.city}
        owners[owner_id] = rec
        return rec

    @app.post("/api/pets", status_code=201)
    def create_pet(payload: PetCreate) -> dict:
        if payload.owner_id not in owners:
            raise HTTPException(status_code=404, detail="Owner not found")
        # PC01: Boundary fault allowing negative pet age
        if payload.age_years < 0 and resolved_fault != "PC01":
            raise HTTPException(status_code=422, detail="age_years must be >= 0")
        # PC02: Uniqueness fault allowing duplicate microchip
        if resolved_fault != "PC02" and any(p["microchip"] == payload.microchip for p in pets.values()):
            raise HTTPException(status_code=409, detail="Duplicate microchip")
        seq["pet"] += 1
        pet_id = seq["pet"]
        rec = {
            "id": pet_id,
            "owner_id": payload.owner_id,
            "name": payload.name,
            "microchip": payload.microchip,
            "birth_date": payload.birth_date.isoformat(),
            "age_years": payload.age_years,
        }
        pets[pet_id] = rec
        visits[pet_id] = []
        return rec

    @app.post("/api/visits", status_code=201)
    def create_visit(payload: VisitCreate) -> dict:
        pet = pets.get(payload.pet_id)
        if pet is None:
            raise HTTPException(status_code=404, detail="Pet not found")
        # PC03: Temporal order fault allowing visit_date < birth_date
        if resolved_fault != "PC03" and payload.visit_date < date.fromisoformat(pet["birth_date"]):
            raise HTTPException(status_code=400, detail="visit_date cannot precede birth_date")
        rec = {
            "pet_id": payload.pet_id,
            "visit_date": payload.visit_date.isoformat(),
            "description": payload.description,
        }
        # PC04: DB side-effect omitted (returns 201 without persisting visit)
        if resolved_fault != "PC04":
            visits[payload.pet_id].append(rec)
        return rec

    @app.get("/api/pets/{pet_id}/visits")
    def get_pet_visits(pet_id: int) -> list[dict]:
        if pet_id not in pets:
            raise HTTPException(status_code=404, detail="Pet not found")
        return visits[pet_id]

    return app
