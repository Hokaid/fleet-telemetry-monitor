"""SQLite persistence and domain operations.

The API layer is intentionally thin; this module owns the transactions that
need to stay correct under concurrent telemetry writes.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .constants import (
    CHARGING_MOVEMENT_THRESHOLD_MPS,
    FLEET_VEHICLE_IDS,
    HIGH_SPEED_THRESHOLD_MPS,
    LOW_BATTERY_THRESHOLD,
    STATUSES,
    ZONES,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "fleet.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('idle', 'moving', 'charging', 'fault')),
    battery_pct INTEGER NOT NULL CHECK (battery_pct BETWEEN 0 AND 100),
    lat REAL,
    lon REAL,
    speed_mps REAL NOT NULL DEFAULT 0,
    last_seen TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telemetry_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    timestamp TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    battery_pct INTEGER NOT NULL CHECK (battery_pct BETWEEN 0 AND 100),
    speed_mps REAL NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('idle', 'moving', 'charging', 'fault')),
    error_codes_json TEXT NOT NULL,
    zone_entered TEXT REFERENCES zones(zone_id),
    received_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_vehicle_timestamp
    ON telemetry_events(vehicle_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS anomalies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    telemetry_event_id INTEGER NOT NULL REFERENCES telemetry_events(id),
    type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('warning', 'critical')),
    message TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_anomalies_vehicle_timestamp
    ON anomalies(vehicle_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_anomalies_timestamp
    ON anomalies(timestamp DESC);

CREATE TABLE IF NOT EXISTS zones (
    zone_id TEXT PRIMARY KEY,
    entry_count INTEGER NOT NULL DEFAULT 0 CHECK (entry_count >= 0),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS missions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    mission_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'completed', 'cancelled')),
    started_at TEXT NOT NULL,
    cancelled_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_active_mission_per_vehicle
    ON missions(vehicle_id)
    WHERE status = 'active';

CREATE TABLE IF NOT EXISTS maintenance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    mission_id INTEGER REFERENCES missions(id),
    status TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_open_maintenance_per_vehicle
    ON maintenance_records(vehicle_id)
    WHERE resolved_at IS NULL;
"""


def configured_db_path() -> str:
    return os.environ.get("FLEET_DB_PATH", str(DEFAULT_DB_PATH))


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = str(db_path or configured_db_path())
    connection = sqlite3.connect(
        path,
        timeout=30.0,
        isolation_level=None,
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    if path != ":memory:":
        connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def write_transaction(db_path: str | Path | None = None) -> Iterable[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def normalize_timestamp(value: datetime | str) -> str:
    if isinstance(value, datetime):
        timestamp = value
    else:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))

    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def validate_vehicle_id(vehicle_id: str) -> None:
    if vehicle_id not in FLEET_VEHICLE_IDS:
        raise ValueError(f"unknown vehicle_id '{vehicle_id}'; expected one of v-01 through v-50")


def validate_status(status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"invalid status '{status}'")


def validate_zone(zone_id: str | None) -> None:
    if zone_id is not None and zone_id not in ZONES:
        raise ValueError(f"unknown zone_entered '{zone_id}'")


def init_db(db_path: str | Path | None = None) -> None:
    now = utc_now_iso()
    with write_transaction(db_path) as connection:
        connection.executescript(SCHEMA)
        connection.executemany(
            "INSERT OR IGNORE INTO zones(zone_id, entry_count, updated_at) VALUES (?, 0, ?)",
            [(zone_id, now) for zone_id in ZONES],
        )
        connection.executemany(
            """
            INSERT OR IGNORE INTO vehicles(
                vehicle_id, status, battery_pct, lat, lon, speed_mps, last_seen, updated_at
            )
            VALUES (?, 'idle', 100, NULL, NULL, 0, NULL, ?)
            """,
            [(vehicle_id, now) for vehicle_id in FLEET_VEHICLE_IDS],
        )
        for vehicle_id in FLEET_VEHICLE_IDS:
            connection.execute(
                """
                INSERT OR IGNORE INTO missions(vehicle_id, mission_name, status, started_at)
                VALUES (?, ?, 'active', ?)
                """,
                (vehicle_id, f"mission-{vehicle_id}", now),
            )


def detect_anomalies(event: dict[str, Any]) -> list[dict[str, str]]:
    anomalies: list[dict[str, str]] = []
    status = str(event["status"])
    battery_pct = int(event["battery_pct"])
    speed_mps = float(event["speed_mps"])
    error_codes = list(event.get("error_codes") or [])

    if status == "fault":
        anomalies.append(
            {
                "type": "fault_status",
                "severity": "critical",
                "message": "Vehicle reported fault status.",
            }
        )

    if error_codes:
        anomalies.append(
            {
                "type": "reported_error_codes",
                "severity": "critical" if status == "fault" else "warning",
                "message": f"Vehicle reported error codes: {', '.join(error_codes)}.",
            }
        )

    if battery_pct < LOW_BATTERY_THRESHOLD:
        anomalies.append(
            {
                "type": "low_battery",
                "severity": "warning",
                "message": f"Battery is below {LOW_BATTERY_THRESHOLD}% ({battery_pct}%).",
            }
        )

    if speed_mps > HIGH_SPEED_THRESHOLD_MPS:
        anomalies.append(
            {
                "type": "high_speed",
                "severity": "critical",
                "message": f"Speed exceeds {HIGH_SPEED_THRESHOLD_MPS:.1f} m/s ({speed_mps:.2f} m/s).",
            }
        )

    if status == "charging" and speed_mps > CHARGING_MOVEMENT_THRESHOLD_MPS:
        anomalies.append(
            {
                "type": "moving_while_charging",
                "severity": "warning",
                "message": "Vehicle is moving while reporting charging status.",
            }
        )

    return anomalies


def record_telemetry(event: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    vehicle_id = str(event["vehicle_id"])
    status = str(event["status"])
    zone_entered = event.get("zone_entered")
    error_codes = list(event.get("error_codes") or [])

    validate_vehicle_id(vehicle_id)
    validate_status(status)
    validate_zone(zone_entered)

    timestamp = normalize_timestamp(event["timestamp"])
    received_at = utc_now_iso()
    event_for_detection = {**event, "timestamp": timestamp, "error_codes": error_codes}
    anomaly_defs = detect_anomalies(event_for_detection)

    with write_transaction(db_path) as connection:
        previous_vehicle = connection.execute(
            "SELECT status FROM vehicles WHERE vehicle_id = ?",
            (vehicle_id,),
        ).fetchone()
        if previous_vehicle is None:
            raise ValueError(f"vehicle '{vehicle_id}' has not been initialized")

        cursor = connection.execute(
            """
            INSERT INTO telemetry_events(
                vehicle_id, timestamp, lat, lon, battery_pct, speed_mps, status,
                error_codes_json, zone_entered, received_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                vehicle_id,
                timestamp,
                float(event["lat"]),
                float(event["lon"]),
                int(event["battery_pct"]),
                float(event["speed_mps"]),
                status,
                json.dumps(error_codes),
                zone_entered,
                received_at,
            ),
        )
        telemetry_event_id = int(cursor.lastrowid)

        if zone_entered is not None:
            zone_cursor = connection.execute(
                """
                UPDATE zones
                SET entry_count = entry_count + 1,
                    updated_at = ?
                WHERE zone_id = ?
                """,
                (received_at, zone_entered),
            )
            if zone_cursor.rowcount != 1:
                raise ValueError(f"failed to increment zone '{zone_entered}'")

        connection.execute(
            """
            UPDATE vehicles
            SET status = ?,
                battery_pct = ?,
                lat = ?,
                lon = ?,
                speed_mps = ?,
                last_seen = ?,
                updated_at = ?
            WHERE vehicle_id = ?
            """,
            (
                status,
                int(event["battery_pct"]),
                float(event["lat"]),
                float(event["lon"]),
                float(event["speed_mps"]),
                timestamp,
                received_at,
                vehicle_id,
            ),
        )

        maintenance_record = None
        if status == "fault" and previous_vehicle["status"] != "fault":
            maintenance_record = cancel_active_mission_and_create_maintenance_locked(
                connection,
                vehicle_id,
                "fault status reported by telemetry",
                received_at,
            )

        for anomaly in anomaly_defs:
            connection.execute(
                """
                INSERT INTO anomalies(
                    vehicle_id, telemetry_event_id, type, severity, message, timestamp, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vehicle_id,
                    telemetry_event_id,
                    anomaly["type"],
                    anomaly["severity"],
                    anomaly["message"],
                    timestamp,
                    received_at,
                ),
            )

    return {
        "telemetry_event_id": telemetry_event_id,
        "vehicle_id": vehicle_id,
        "anomalies_detected": len(anomaly_defs),
        "zone_counted": zone_entered,
        "maintenance_record": maintenance_record,
    }


def cancel_active_mission_and_create_maintenance_locked(
    connection: sqlite3.Connection,
    vehicle_id: str,
    reason: str,
    timestamp: str,
) -> dict[str, Any] | None:
    active_mission = connection.execute(
        """
        SELECT id
        FROM missions
        WHERE vehicle_id = ? AND status = 'active'
        """,
        (vehicle_id,),
    ).fetchone()

    mission_id = int(active_mission["id"]) if active_mission is not None else None
    if mission_id is not None:
        connection.execute(
            """
            UPDATE missions
            SET status = 'cancelled',
                cancelled_at = ?
            WHERE id = ? AND status = 'active'
            """,
            (timestamp, mission_id),
        )

    connection.execute(
        """
        INSERT OR IGNORE INTO maintenance_records(
            vehicle_id, mission_id, status, reason, created_at, resolved_at
        )
        VALUES (?, ?, 'open', ?, ?, NULL)
        """,
        (vehicle_id, mission_id, reason, timestamp),
    )

    return row_to_dict(
        connection.execute(
            """
            SELECT *
            FROM maintenance_records
            WHERE vehicle_id = ? AND resolved_at IS NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (vehicle_id,),
        ).fetchone()
    )


def update_vehicle_status(
    vehicle_id: str,
    status: str,
    reason: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    validate_vehicle_id(vehicle_id)
    validate_status(status)
    timestamp = utc_now_iso()

    with write_transaction(db_path) as connection:
        previous_vehicle = connection.execute(
            "SELECT * FROM vehicles WHERE vehicle_id = ?",
            (vehicle_id,),
        ).fetchone()
        if previous_vehicle is None:
            raise ValueError(f"vehicle '{vehicle_id}' has not been initialized")

        connection.execute(
            """
            UPDATE vehicles
            SET status = ?,
                updated_at = ?
            WHERE vehicle_id = ?
            """,
            (status, timestamp, vehicle_id),
        )

        transitioned_to_fault = status == "fault" and previous_vehicle["status"] != "fault"
        maintenance_record = None
        if transitioned_to_fault:
            maintenance_record = cancel_active_mission_and_create_maintenance_locked(
                connection,
                vehicle_id,
                reason or "vehicle status update transitioned to fault",
                timestamp,
            )

        current_vehicle = row_to_dict(
            connection.execute(
                "SELECT * FROM vehicles WHERE vehicle_id = ?",
                (vehicle_id,),
            ).fetchone()
        )

    return {
        "vehicle": current_vehicle,
        "transitioned_to_fault": transitioned_to_fault,
        "maintenance_record": maintenance_record,
    }


def list_vehicles(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    connection = connect(db_path)
    try:
        rows = connection.execute(
            """
            WITH latest_anomaly AS (
                SELECT a.*
                FROM anomalies a
                JOIN (
                    SELECT vehicle_id, MAX(id) AS id
                    FROM anomalies
                    GROUP BY vehicle_id
                ) latest
                    ON latest.id = a.id
            )
            SELECT
                v.vehicle_id,
                v.status,
                v.battery_pct,
                v.lat,
                v.lon,
                v.speed_mps,
                v.last_seen,
                v.updated_at,
                a.id AS anomaly_id,
                a.type AS anomaly_type,
                a.severity AS anomaly_severity,
                a.message AS anomaly_message,
                a.timestamp AS anomaly_timestamp
            FROM vehicles v
            LEFT JOIN latest_anomaly a
                ON a.vehicle_id = v.vehicle_id
            ORDER BY v.vehicle_id ASC
            """
        ).fetchall()
    finally:
        connection.close()

    vehicles: list[dict[str, Any]] = []
    for row in rows:
        latest_anomaly = None
        if row["anomaly_id"] is not None:
            latest_anomaly = {
                "id": row["anomaly_id"],
                "type": row["anomaly_type"],
                "severity": row["anomaly_severity"],
                "message": row["anomaly_message"],
                "timestamp": row["anomaly_timestamp"],
            }
        vehicles.append(
            {
                "vehicle_id": row["vehicle_id"],
                "status": row["status"],
                "battery_pct": row["battery_pct"],
                "lat": row["lat"],
                "lon": row["lon"],
                "speed_mps": row["speed_mps"],
                "last_seen": row["last_seen"],
                "updated_at": row["updated_at"],
                "latest_anomaly": latest_anomaly,
            }
        )
    return vehicles


def get_fleet_state(db_path: str | Path | None = None) -> dict[str, Any]:
    connection = connect(db_path)
    try:
        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS count
            FROM vehicles
            GROUP BY status
            """
        ).fetchall()
    finally:
        connection.close()

    counts = {status: 0 for status in STATUSES}
    for row in rows:
        counts[row["status"]] = int(row["count"])

    return {
        "total": sum(counts.values()),
        "statuses": counts,
        "as_of": utc_now_iso(),
    }


def get_zone_counts(db_path: str | Path | None = None) -> dict[str, Any]:
    connection = connect(db_path)
    try:
        rows = connection.execute("SELECT zone_id, entry_count, updated_at FROM zones").fetchall()
    finally:
        connection.close()

    by_zone = {row["zone_id"]: row for row in rows}
    return {
        "zones": [
            {
                "zone_id": zone_id,
                "entry_count": int(by_zone[zone_id]["entry_count"]),
                "updated_at": by_zone[zone_id]["updated_at"],
            }
            for zone_id in ZONES
        ],
        "as_of": utc_now_iso(),
    }


def query_anomalies(
    vehicle_id: str | None = None,
    start: datetime | str | None = None,
    end: datetime | str | None = None,
    limit: int = 100,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    if vehicle_id is not None:
        validate_vehicle_id(vehicle_id)
    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500")

    clauses: list[str] = []
    params: list[Any] = []
    if vehicle_id is not None:
        clauses.append("vehicle_id = ?")
        params.append(vehicle_id)
    if start is not None:
        clauses.append("timestamp >= ?")
        params.append(normalize_timestamp(start))
    if end is not None:
        clauses.append("timestamp <= ?")
        params.append(normalize_timestamp(end))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    connection = connect(db_path)
    try:
        rows = connection.execute(
            f"""
            SELECT id, vehicle_id, telemetry_event_id, type, severity, message, timestamp, created_at
            FROM anomalies
            {where_sql}
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    finally:
        connection.close()

    return [dict(row) for row in rows]


def get_vehicle_operational_state(vehicle_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    validate_vehicle_id(vehicle_id)
    connection = connect(db_path)
    try:
        vehicle = row_to_dict(
            connection.execute("SELECT * FROM vehicles WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
        )
        active_mission = row_to_dict(
            connection.execute(
                """
                SELECT *
                FROM missions
                WHERE vehicle_id = ? AND status = 'active'
                ORDER BY id DESC
                LIMIT 1
                """,
                (vehicle_id,),
            ).fetchone()
        )
        cancelled_missions = [
            dict(row)
            for row in connection.execute(
                """
                SELECT *
                FROM missions
                WHERE vehicle_id = ? AND status = 'cancelled'
                ORDER BY id ASC
                """,
                (vehicle_id,),
            ).fetchall()
        ]
        open_maintenance_records = [
            dict(row)
            for row in connection.execute(
                """
                SELECT *
                FROM maintenance_records
                WHERE vehicle_id = ? AND resolved_at IS NULL
                ORDER BY id ASC
                """,
                (vehicle_id,),
            ).fetchall()
        ]
    finally:
        connection.close()

    return {
        "vehicle": vehicle,
        "active_mission": active_mission,
        "cancelled_missions": cancelled_missions,
        "open_maintenance_records": open_maintenance_records,
    }
