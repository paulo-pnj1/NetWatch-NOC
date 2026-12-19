export type DataSource = "real" | "simulated";
export type Severity = "critical" | "high" | "medium" | "low" | "informational";
export type DeviceStatus = "unknown" | "online" | "offline";
export type DeviceType =
  | "router" | "switch" | "firewall" | "linux_server" | "windows_server" | "docker_host" | "workstation";
export type Role = "administrator" | "operator";

export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "informational"];
export const DEVICE_TYPES: DeviceType[] = [
  "router", "switch", "firewall", "linux_server", "windows_server", "docker_host", "workstation",
];

export type User = { id: number; username: string; role: Role; is_active: boolean };

export type Device = {
  id: number; name: string; ip_address: string; device_type: DeviceType;
  operating_system: string | null; location: string | null; data_source: DataSource;
  monitoring_enabled: boolean; status: DeviceStatus; last_checked_at: string | null;
  checks: string[]; check_config: Record<string, string | number>;
  check_status: Record<string, { ok: boolean; message: string; pending?: boolean }>;
  simulated_fault: string | null;
  cpu_percent: number | null; ram_percent: number | null; disk_percent: number | null;
  latency_ms: number | null; packet_loss_percent: number | null; uptime_seconds: number | null;
  worst_severity: Severity | null; created_at: string; updated_at: string;
};

export type Page<T> = { total: number; items: T[] };

export type Incident = {
  id: number; device_id: number; device_name: string; data_source: DataSource; rule: string | null;
  title: string; description: string; severity: Severity; status: "open" | "acknowledged" | "resolved";
  resolution_notes: string | null; opened_at: string; acknowledged_at: string | null;
  acknowledged_by: string | null; resolved_at: string | null; resolved_by: string | null;
};

export type Alert = {
  id: number; device_id: number; device_name: string; data_source: DataSource; incident_id: number | null;
  message: string; severity: Severity; status: "active" | "acknowledged" | "resolved"; created_at: string;
  acknowledged_at: string | null; acknowledged_by: string | null; resolved_at: string | null; resolved_by: string | null;
};

export type Summary = {
  total_devices: number; online: number; offline: number; unknown: number; monitoring_disabled: number;
  active_incidents: number; incidents_by_severity: Record<Severity, number>; critical_alerts: number;
  availability_24h_percent: number | null; devices_by_data_source: Partial<Record<DataSource, number>>;
};

export type SeriesPoint = { t: string; avg: number | null; max: number | null; sum?: number | null };

export type Service = { id: number; name: string; port: number; status: "unknown" | "up" | "down"; last_checked_at: string | null };
export type NetInterface = { if_index: number; name: string; oper_status: string; speed_mbps: number | null; in_bps: number | null; out_bps: number | null; updated_at: string };
export type ContainerInfo = { container_id: string; name: string; image: string; state: string; status_text: string };

export type Topology = {
  nodes: { id: number; name: string; ip_address: string; device_type: DeviceType; status: DeviceStatus;
    data_source: DataSource; monitoring_enabled: boolean; worst_severity: Severity | null }[];
  links: { id: number; a: number; b: number; label: string | null }[];
};

export type SystemStatus = {
  collector: { status: string; detail: string };
  integrations: { name: string; status: "configured" | "pending configuration"; detail: string }[];
};

export type Thresholds = {
  cpu_percent: number; ram_percent: number; disk_percent: number; latency_ms: number; packet_loss_percent: number;
};

export type AuditEntry = {
  id: number; created_at: string; username: string | null; action: string; target_type: string | null;
  target_id: number | null; details: Record<string, unknown> | null; ip_address: string | null;
};
