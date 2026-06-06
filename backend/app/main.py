"""FastAPI entrypoint for the fleet telemetry monitoring service."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware

from .schemas import TelemetryEventIn, VehicleStatusUpdateIn
from .store import (
    get_fleet_state,
    get_zone_counts,
    init_db,
    list_vehicles,
    query_anomalies,
    record_telemetry,
    update_vehicle_status,
)


def cors_origins() -> list[str]:
    configured = os.environ.get("FLEET_CORS_ORIGINS")
    if configured:
        return [origin.strip() for origin in configured.split(",") if origin.strip()]
    return ["http://localhost:5173", "http://127.0.0.1:5173"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Fleet Telemetry Monitor",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/telemetry", status_code=status.HTTP_202_ACCEPTED)
def post_telemetry(payload: TelemetryEventIn) -> dict:
    try:
        return record_telemetry(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@app.get("/vehicles")
def get_vehicles() -> dict:
    return {"vehicles": list_vehicles()}


@app.put("/vehicles/{vehicle_id}/status")
def put_vehicle_status(vehicle_id: str, payload: VehicleStatusUpdateIn) -> dict:
    try:
        return update_vehicle_status(vehicle_id, payload.status, payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@app.get("/fleet/state")
def fleet_state() -> dict:
    return get_fleet_state()


@app.get("/zones/counts")
def zone_counts() -> dict:
    return get_zone_counts()


@app.get("/anomalies")
def anomalies(
    vehicle_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    try:
        return {"anomalies": query_anomalies(vehicle_id=vehicle_id, start=start, end=end, limit=limit)}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
