import type { DashboardData, FleetState, Vehicle, ZoneCount } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${detail}`);
  }
  return response.json() as Promise<T>;
}

export async function fetchDashboardData(): Promise<DashboardData> {
  const [vehiclesResponse, fleet, zonesResponse] = await Promise.all([
    getJson<{ vehicles: Vehicle[] }>("/vehicles"),
    getJson<FleetState>("/fleet/state"),
    getJson<{ zones: ZoneCount[] }>("/zones/counts"),
  ]);

  return {
    vehicles: vehiclesResponse.vehicles,
    fleet,
    zones: zonesResponse.zones,
  };
}
