# Fleet Telemetry Monitor

A small fullstack fleet monitoring slice for 50 autonomous industrial vehicles. The backend accepts telemetry, persists events in SQLite, detects anomalies, keeps concurrent-safe zone entry counters, and atomically handles fault transitions. The frontend is a React + TypeScript dashboard that polls live fleet state.

## Stack

- Backend: FastAPI, Pydantic, stdlib `sqlite3`
- Database: SQLite in WAL mode, stored at `backend/fleet.db` by default
- Frontend: React, TypeScript, Vite
- Tests: stdlib `unittest` focused on persistence and concurrency behavior

## Run The Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --reload --app-dir backend
```

The API will be available at `http://localhost:8000`. The database is initialized automatically on startup with 50 vehicles, 50 active missions, and the 20 configured zones.

Optional environment variables:

- `FLEET_DB_PATH=/path/to/fleet.db`
- `FLEET_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`

## Run The Dashboard

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Set `VITE_API_BASE_URL` if the API is not running on `http://localhost:8000`.

## API Quick Reference

- `GET /health`
- `POST /telemetry`
- `GET /vehicles`
- `GET /fleet/state`
- `GET /zones/counts`
- `GET /anomalies?vehicle_id=v-01&start=2026-06-06T00:00:00Z&end=2026-06-07T00:00:00Z`
- `PUT /vehicles/{vehicle_id}/status`

Sample telemetry event:

```bash
curl -X POST http://localhost:8000/telemetry \
  -H 'Content-Type: application/json' \
  -d '{
    "vehicle_id": "v-12",
    "timestamp": "2026-06-06T12:00:00Z",
    "lat": 37.41,
    "lon": -122.08,
    "battery_pct": 78,
    "speed_mps": 1.2,
    "status": "moving",
    "error_codes": [],
    "zone_entered": "charging_bay_1"
  }'
```

Fault status update:

```bash
curl -X PUT http://localhost:8000/vehicles/v-12/status \
  -H 'Content-Type: application/json' \
  -d '{"status": "fault", "reason": "operator reported hydraulic leak"}'
```

## Load Simulation

Start the backend, then run:

```bash
python scripts/simulate_load.py --events 500 --workers 50
```

The script posts concurrent telemetry events using only Python standard library modules.

## Tests

The core persistence tests do not require FastAPI to be installed:

```bash
python -m unittest discover backend/tests
```

They cover concurrent zone increments, concurrent fault transitions, and telemetry-triggered anomaly/maintenance behavior.

## Notes

The ADR is in [docs/adr.md](docs/adr.md). The AI interaction log is in [AI_INTERACTION_LOG.md](AI_INTERACTION_LOG.md).
