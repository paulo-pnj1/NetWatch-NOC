"use client";

import Link from "next/link";
import { useState } from "react";
import { DeviceForm } from "@/components/DeviceForm";
import { Button, Empty, ErrorNote, Meter, Panel, SeverityBadge, SourceBadge, StatusDot, inputClass, tdClass, thClass, timeAgo, typeLabel } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useQuery } from "@/lib/live";
import { sourceParam, useSource } from "@/lib/source";
import { DEVICE_TYPES, type Device, type Page } from "@/lib/types";

export default function DevicesPage() {
  const { isAdmin } = useAuth();
  const { source } = useSource();
  const ds = sourceParam(source);
  const { data, error, reload } = useQuery(() => api<Page<Device>>(`/devices${qs({ data_source: ds, limit: 500 })}`), [ds]);
  const [search, setSearch] = useState("");
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState<Device | "new" | null>(null);
  const [actionError, setActionError] = useState<string>();

  const items = (data?.items ?? []).filter((d) =>
    (!type || d.device_type === type) && (!status || d.status === status) &&
    (!search || `${d.name} ${d.ip_address} ${d.location ?? ""}`.toLowerCase().includes(search.toLowerCase())));

  async function run(action: () => Promise<unknown>) {
    setActionError(undefined);
    try { await action(); await reload(); } catch (e) { setActionError(e instanceof Error ? e.message : "Failed"); }
  }

  return (
    <Panel title={`Devices (${items.length})`} actions={isAdmin && <Button variant="primary" onClick={() => setEditing("new")}>Register device</Button>}>
      <ErrorNote message={error ?? actionError} />
      <div className="mb-3 flex flex-wrap gap-2">
        <input aria-label="Search devices" placeholder="Search name, IP, location" value={search} onChange={(e) => setSearch(e.target.value)} className={`${inputClass} max-w-xs`} />
        <select aria-label="Filter by type" value={type} onChange={(e) => setType(e.target.value)} className={`${inputClass} !w-auto`}>
          <option value="">All types</option>{DEVICE_TYPES.map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}
        </select>
        <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)} className={`${inputClass} !w-auto`}>
          <option value="">Any status</option><option value="online">Online</option><option value="offline">Offline</option><option value="unknown">Unknown</option>
        </select>
      </div>
      {items.length === 0 ? <Empty>{data ? "No devices match. Register one, or load the simulated demo from the Simulation page." : "Loading…"}</Empty> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr>
              {["Status", "Name", "IP address", "Type", "OS", "Location", "CPU", "RAM", "Disk", "Last check", "Incident", ""].map((h) => <th key={h} className={thClass}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-800">
              {items.map((d) => (
                <tr key={d.id} className="hover:bg-slate-800/40">
                  <td className={tdClass}><StatusDot status={d.status} disabled={!d.monitoring_enabled} /></td>
                  <td className={`${tdClass} whitespace-nowrap`}><Link href={`/devices/${d.id}`} className="text-sky-300 hover:underline">{d.name}</Link> <SourceBadge source={d.data_source} /></td>
                  <td className={`${tdClass} font-mono text-xs`}>{d.ip_address}</td>
                  <td className={`${tdClass} capitalize`}>{typeLabel(d.device_type)}</td>
                  <td className={`${tdClass} text-slate-400`}>{d.operating_system ?? "—"}</td>
                  <td className={`${tdClass} text-slate-400`}>{d.location ?? "—"}</td>
                  <td className={tdClass}><Meter value={d.cpu_percent} /></td>
                  <td className={tdClass}><Meter value={d.ram_percent} /></td>
                  <td className={tdClass}><Meter value={d.disk_percent} /></td>
                  <td className={`${tdClass} whitespace-nowrap text-xs text-slate-500`}>{timeAgo(d.last_checked_at)}</td>
                  <td className={tdClass}>{d.worst_severity ? <SeverityBadge severity={d.worst_severity} /> : <span className="text-slate-600">—</span>}</td>
                  <td className={`${tdClass} whitespace-nowrap text-right`}>
                    {isAdmin && (
                      <span className="inline-flex gap-1">
                        <Button onClick={() => setEditing(d)}>Edit</Button>
                        <Button onClick={() => run(() => api(`/devices/${d.id}`, { method: "PATCH", body: { monitoring_enabled: !d.monitoring_enabled } }))}>
                          {d.monitoring_enabled ? "Pause" : "Resume"}
                        </Button>
                        <Button variant="danger" onClick={() => { if (confirm(`Delete ${d.name}? Devices with incident history cannot be deleted; pause them instead.`)) void run(() => api(`/devices/${d.id}`, { method: "DELETE" })); }}>Delete</Button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && <DeviceForm device={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} onSaved={reload} />}
    </Panel>
  );
}
