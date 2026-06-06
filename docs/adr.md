# Architecture Decision Record

## Context

The prompt asks for a 5-6 hour vertical slice of a fleet telemetry monitoring service for 50 vehicles emitting 1 Hz telemetry, with special attention to concurrent writes, zone traversal counts, anomaly detection, fault transitions, and a small live dashboard.

## Decisions

1. **FastAPI with SQLite/WAL and explicit transactions.** FastAPI keeps the API layer small and easy to run. SQLite is enough for 50 Hz ingest plus bursts in a take-home setting, avoids external infrastructure, and is simple for reviewers to start locally. The backend uses one connection per operation, `busy_timeout`, WAL mode, and `BEGIN IMMEDIATE` for writes so concurrent writers serialize cleanly instead of losing updates.

2. **Atomic zone increments in SQL.** Zone entries are counted with `UPDATE zones SET entry_count = entry_count + 1` inside the same transaction that inserts the telemetry event. This avoids read-modify-write races when many vehicles enter the same charging zone at the same time.

3. **Fault transition logic lives in the persistence layer.** Both telemetry ingestion and the explicit status endpoint call the same transactional path. When a vehicle first transitions to `fault`, the active mission is cancelled and an open maintenance record is inserted in the same write transaction. Partial unique indexes ensure only one active mission and one open maintenance record can exist per vehicle.

4. **Dashboard polling instead of websockets.** Polling every two seconds is sufficient for this slice, simpler to operate, and easier to verify. With 50 vehicles, the payload is small. Websockets would become attractive if latency requirements were stricter or if the dashboard count grew substantially.

## Anomaly Definition

An anomaly is recorded in real time when telemetry has any of these conditions:

- `status == "fault"`
- non-empty `error_codes`
- `battery_pct < 15`
- `speed_mps > 4.0`
- `status == "charging"` while `speed_mps > 0.2`

These rules are intentionally deterministic and explainable. They cover safety-critical faults, operator-visible error codes, low battery risk, implausible industrial vehicle speed, and contradictory charging/movement state.

## Assumptions And Unclear Requirements

- Vehicle IDs are the fixed set `v-01` through `v-50`.
- Zone geometry is not modeled; `zone_entered` is trusted as edge-computed boundary crossing input.
- The "active mission" can be represented as a single active row per vehicle and is seeded at startup for the demo.
- Duplicate telemetry events are not deduplicated because the prompt does not specify event IDs or idempotency keys.
- "Current aggregate fleet state" means the latest persisted status per vehicle.

## Scaling Changes

"Significantly" means hundreds or thousands of vehicles, multiple dashboard users, or sustained ingest well above a single SQLite writer. At that point I would move writes to Postgres, keep zone increments as transactional row updates or event-derived materialized counts, add a queue for ingest smoothing, and consider websocket/SSE fanout for dashboards. I would also add idempotency keys, partition telemetry storage by time, and introduce background rollups for historical analytics.

## Deliberately Left Out

- Authentication and authorization
- Full mission lifecycle APIs
- Telemetry deduplication and replay handling
- Rich geospatial modeling
- Production observability, tracing, and deployment manifests

Those are important in production, but they would dilute the requested concurrency and monitoring slice within the time budget.
