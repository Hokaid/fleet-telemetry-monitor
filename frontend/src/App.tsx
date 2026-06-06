import { useEffect, useMemo, useState } from "react";
import { fetchDashboardData } from "./api";
import type { DashboardData, Vehicle, VehicleStatus, ZoneCount } from "./types";

const STATUS_ORDER: VehicleStatus[] = ["moving", "idle", "charging", "fault"];

function formatTime(value: string | null): string {
  if (!value) return "never";
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(value));
}

function statusClass(status: VehicleStatus): string {
  return `status status-${status}`;
}

function Battery({ pct }: { pct: number }) {
  const colorClass = pct < 15 ? "battery-low" : pct < 35 ? "battery-mid" : "battery-good";
  return (
    <div className="battery-cell" aria-label={`${pct}% battery`}>
      <div className="battery-track">
        <div className={`battery-fill ${colorClass}`} style={{ width: `${pct}%` }} />
      </div>
      <span>{pct}%</span>
    </div>
  );
}

function VehicleRow({ vehicle }: { vehicle: Vehicle }) {
  const anomalyLabel = vehicle.latest_anomaly?.type.split("_").join(" ");

  return (
    <tr>
      <td className="vehicle-id">{vehicle.vehicle_id}</td>
      <td>
        <span className={statusClass(vehicle.status)}>{vehicle.status}</span>
      </td>
      <td>
        <Battery pct={vehicle.battery_pct} />
      </td>
      <td>{vehicle.speed_mps.toFixed(1)} m/s</td>
      <td>{formatTime(vehicle.last_seen)}</td>
      <td>
        {vehicle.latest_anomaly ? (
          <span className={`anomaly anomaly-${vehicle.latest_anomaly.severity}`}>
            {anomalyLabel}
          </span>
        ) : (
          <span className="muted">none</span>
        )}
      </td>
    </tr>
  );
}

function ZoneList({ zones }: { zones: ZoneCount[] }) {
  const sortedZones = [...zones].sort((a, b) => b.entry_count - a.entry_count);
  return (
    <div className="zone-grid">
      {sortedZones.map((zone) => (
        <div className="zone-row" key={zone.zone_id}>
          <span>{zone.zone_id.split("_").join(" ")}</span>
          <strong>{zone.entry_count.toLocaleString()}</strong>
        </div>
      ))}
    </div>
  );
}

function App() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  useEffect(() => {
    let mounted = true;

    async function load() {
      try {
        const nextData = await fetchDashboardData();
        if (!mounted) return;
        setData(nextData);
        setError(null);
        setLastUpdated(new Date());
      } catch (caught) {
        if (!mounted) return;
        setError(caught instanceof Error ? caught.message : "Unable to load dashboard data");
      } finally {
        if (mounted) setIsLoading(false);
      }
    }

    void load();
    const interval = window.setInterval(load, 2000);
    return () => {
      mounted = false;
      window.clearInterval(interval);
    };
  }, []);

  const vehicles = data?.vehicles ?? [];
  const fleet = data?.fleet;
  const zones = data?.zones ?? [];

  const anomalyCount = useMemo(
    () => vehicles.filter((vehicle) => vehicle.latest_anomaly !== null).length,
    [vehicles],
  );

  const sortedVehicles = useMemo(
    () =>
      [...vehicles].sort((a, b) => {
        if (a.status === "fault" && b.status !== "fault") return -1;
        if (a.status !== "fault" && b.status === "fault") return 1;
        return a.vehicle_id.localeCompare(b.vehicle_id);
      }),
    [vehicles],
  );

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Fleet telemetry monitor</p>
          <h1>Current fleet state</h1>
        </div>
        <div className="topbar-meta">
          <span>{lastUpdated ? `Updated ${formatTime(lastUpdated.toISOString())}` : "Waiting for data"}</span>
          <span className={error ? "connection connection-error" : "connection"} />
        </div>
      </header>

      {error && <div className="alert">API error: {error}</div>}

      <section className="metric-grid" aria-label="Fleet status counts">
        {STATUS_ORDER.map((status) => (
          <div className="metric" key={status}>
            <span>{status}</span>
            <strong>{fleet?.statuses[status] ?? 0}</strong>
          </div>
        ))}
        <div className="metric">
          <span>vehicles</span>
          <strong>{fleet?.total ?? 0}</strong>
        </div>
        <div className="metric">
          <span>with anomalies</span>
          <strong>{anomalyCount}</strong>
        </div>
      </section>

      <div className="content-grid">
        <section className="panel">
          <div className="panel-heading">
            <h2>Vehicles</h2>
            <span>{isLoading ? "Loading" : `${vehicles.length} tracked`}</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Vehicle</th>
                  <th>Status</th>
                  <th>Battery</th>
                  <th>Speed</th>
                  <th>Last seen</th>
                  <th>Latest anomaly</th>
                </tr>
              </thead>
              <tbody>
                {sortedVehicles.map((vehicle) => (
                  <VehicleRow vehicle={vehicle} key={vehicle.vehicle_id} />
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <aside className="panel">
          <div className="panel-heading">
            <h2>Zone entries</h2>
            <span>Live counts</span>
          </div>
          <ZoneList zones={zones} />
        </aside>
      </div>
    </main>
  );
}

export default App;
