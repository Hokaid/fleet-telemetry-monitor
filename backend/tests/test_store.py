from __future__ import annotations

import concurrent.futures
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from backend.app.store import (
    get_vehicle_operational_state,
    get_zone_counts,
    init_db,
    query_anomalies,
    record_telemetry,
    update_vehicle_status,
)


def sample_event(
    vehicle_number: int = 1,
    *,
    status: str = "moving",
    battery_pct: int = 76,
    speed_mps: float = 1.4,
    error_codes: list[str] | None = None,
    zone_entered: str | None = None,
) -> dict:
    return {
        "vehicle_id": f"v-{vehicle_number:02d}",
        "timestamp": datetime.now(timezone.utc),
        "lat": 37.41,
        "lon": -122.08,
        "battery_pct": battery_pct,
        "speed_mps": speed_mps,
        "status": status,
        "error_codes": error_codes or [],
        "zone_entered": zone_entered,
    }


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "fleet-test.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_concurrent_zone_entries_are_all_counted(self) -> None:
        total_events = 200
        zone_id = "charging_bay_1"

        def write_event(index: int) -> None:
            vehicle_number = (index % 50) + 1
            record_telemetry(
                sample_event(vehicle_number, zone_entered=zone_id),
                self.db_path,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=32) as executor:
            futures = [executor.submit(write_event, index) for index in range(total_events)]
            for future in concurrent.futures.as_completed(futures):
                future.result()

        counts = get_zone_counts(self.db_path)["zones"]
        charging_bay = next(zone for zone in counts if zone["zone_id"] == zone_id)
        self.assertEqual(total_events, charging_bay["entry_count"])

    def test_fault_status_update_cancels_mission_and_opens_one_record(self) -> None:
        vehicle_id = "v-01"

        def transition_to_fault() -> None:
            update_vehicle_status(vehicle_id, "fault", "concurrent fault update", self.db_path)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(transition_to_fault) for _ in range(8)]
            for future in concurrent.futures.as_completed(futures):
                future.result()

        state = get_vehicle_operational_state(vehicle_id, self.db_path)
        self.assertEqual("fault", state["vehicle"]["status"])
        self.assertIsNone(state["active_mission"])
        self.assertEqual(1, len(state["cancelled_missions"]))
        self.assertEqual(1, len(state["open_maintenance_records"]))

    def test_telemetry_fault_transition_uses_same_atomic_path(self) -> None:
        result = record_telemetry(
            sample_event(
                2,
                status="fault",
                battery_pct=12,
                speed_mps=0,
                error_codes=["E_STOP"],
            ),
            self.db_path,
        )

        state = get_vehicle_operational_state("v-02", self.db_path)
        anomalies = query_anomalies(vehicle_id="v-02", db_path=self.db_path)

        self.assertIsNotNone(result["maintenance_record"])
        self.assertEqual("fault", state["vehicle"]["status"])
        self.assertIsNone(state["active_mission"])
        self.assertIn("fault_status", {anomaly["type"] for anomaly in anomalies})
        self.assertIn("low_battery", {anomaly["type"] for anomaly in anomalies})
        self.assertIn("reported_error_codes", {anomaly["type"] for anomaly in anomalies})


if __name__ == "__main__":
    unittest.main()
