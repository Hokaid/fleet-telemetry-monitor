"""Shared domain constants for the fleet telemetry service."""

from typing import Final

STATUSES: Final[list[str]] = ["idle", "moving", "charging", "fault"]

FLEET_VEHICLE_IDS: Final[list[str]] = [f"v-{vehicle_number:02d}" for vehicle_number in range(1, 51)]

ZONES: Final[list[str]] = [
    "inbound_dock_a",
    "inbound_dock_b",
    "receiving_staging",
    "aisle_a",
    "aisle_b",
    "aisle_c",
    "high_bay_1",
    "high_bay_2",
    "bulk_storage",
    "pick_zone_1",
    "pick_zone_2",
    "pack_station",
    "sort_belt",
    "outbound_dock_a",
    "outbound_dock_b",
    "shipping_staging",
    "charging_bay_1",
    "charging_bay_2",
    "charging_bay_3",
    "maintenance_bay",
]

LOW_BATTERY_THRESHOLD: Final[int] = 15
HIGH_SPEED_THRESHOLD_MPS: Final[float] = 4.0
CHARGING_MOVEMENT_THRESHOLD_MPS: Final[float] = 0.2
