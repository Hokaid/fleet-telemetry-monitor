"""Pydantic request models for the API layer."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .constants import FLEET_VEHICLE_IDS, ZONES

VehicleStatus = Literal["idle", "moving", "charging", "fault"]


class TelemetryEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle_id: str
    timestamp: datetime
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    battery_pct: int = Field(ge=0, le=100)
    speed_mps: float = Field(ge=0)
    status: VehicleStatus
    error_codes: list[str] = Field(default_factory=list)
    zone_entered: str | None = None

    @field_validator("vehicle_id")
    @classmethod
    def vehicle_must_be_known(cls, value: str) -> str:
        if value not in FLEET_VEHICLE_IDS:
            raise ValueError("vehicle_id must be one of v-01 through v-50")
        return value

    @field_validator("zone_entered")
    @classmethod
    def zone_must_be_known(cls, value: str | None) -> str | None:
        if value is not None and value not in ZONES:
            raise ValueError("zone_entered must be one of the configured warehouse zones")
        return value


class VehicleStatusUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: VehicleStatus
    reason: str | None = Field(default=None, max_length=240)
