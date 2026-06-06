#!/usr/bin/env python3
"""Generate concurrent telemetry events against a running API server."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.constants import FLEET_VEHICLE_IDS, ZONES


STATUSES = ["idle", "moving", "moving", "moving", "charging"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def build_event(vehicle_id: str, zone_probability: float) -> dict:
    status = random.choice(STATUSES)
    speed = 0.0 if status in {"idle", "charging"} else round(random.uniform(0.3, 2.8), 2)
    battery_pct = random.randint(18, 100)
    error_codes: list[str] = []

    if random.random() < 0.03:
        status = "fault"
        error_codes = [random.choice(["E_STOP", "LIDAR_BLOCKED", "MOTOR_TEMP"])]
    elif random.random() < 0.04:
        battery_pct = random.randint(5, 14)

    return {
        "vehicle_id": vehicle_id,
        "timestamp": utc_now_iso(),
        "lat": round(37.40 + random.random() * 0.04, 6),
        "lon": round(-122.10 + random.random() * 0.04, 6),
        "battery_pct": battery_pct,
        "speed_mps": speed,
        "status": status,
        "error_codes": error_codes,
        "zone_entered": random.choice(ZONES) if random.random() < zone_probability else None,
    }


def post_event(base_url: str, event: dict, timeout: float) -> tuple[bool, str]:
    request = Request(
        f"{base_url.rstrip('/')}/telemetry",
        data=json.dumps(event).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return 200 <= response.status < 300, str(response.status)
    except HTTPError as exc:
        return False, f"{exc.code}: {exc.read().decode('utf-8')}"
    except URLError as exc:
        return False, str(exc.reason)


def main() -> None:
    parser = argparse.ArgumentParser(description="Send concurrent telemetry traffic to the API.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--events", type=int, default=500)
    parser.add_argument("--workers", type=int, default=50)
    parser.add_argument("--zone-probability", type=float, default=0.35)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()

    started_at = time.perf_counter()
    events = [
        build_event(FLEET_VEHICLE_IDS[index % len(FLEET_VEHICLE_IDS)], args.zone_probability)
        for index in range(args.events)
    ]

    ok = 0
    failures: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(post_event, args.base_url, event, args.timeout) for event in events]
        for future in concurrent.futures.as_completed(futures):
            success, detail = future.result()
            if success:
                ok += 1
            else:
                failures.append(detail)

    elapsed = time.perf_counter() - started_at
    print(f"sent={args.events} ok={ok} failed={len(failures)} elapsed={elapsed:.2f}s")
    if failures:
        print("first failures:")
        for failure in failures[:5]:
            print(f"- {failure}")


if __name__ == "__main__":
    main()
