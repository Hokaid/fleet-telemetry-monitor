export type VehicleStatus = "idle" | "moving" | "charging" | "fault";

export type LatestAnomaly = {
  id: number;
  type: string;
  severity: "warning" | "critical";
  message: string;
  timestamp: string;
};

export type Vehicle = {
  vehicle_id: string;
  status: VehicleStatus;
  battery_pct: number;
  lat: number | null;
  lon: number | null;
  speed_mps: number;
  last_seen: string | null;
  updated_at: string;
  latest_anomaly: LatestAnomaly | null;
};

export type FleetState = {
  total: number;
  statuses: Record<VehicleStatus, number>;
  as_of: string;
};

export type ZoneCount = {
  zone_id: string;
  entry_count: number;
  updated_at: string;
};

export type DashboardData = {
  vehicles: Vehicle[];
  fleet: FleetState;
  zones: ZoneCount[];
};
