"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { COLORS, TimeChart } from "@/components/charts";
import { Button, Empty, ErrorNote, Meter, Panel, SeverityBadge, SourceBadge, StatusDot, fmtBps, fmtUptime, inputClass, tdClass, thClass, timeAgo, typeLabel } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useQuery } from "@/lib/live";
import type { ContainerInfo, Device, Incident, NetInterface, Page, SeriesPoint, Service } from "@/lib/types";

const RANGES = [{ h: 1, label: "1 h" }, { h: 6, label: "6 h" }, { h: 24, label: "24 h" }, { h: 168, label: "7 d" }];

export default function DeviceDetail() {
  const { id } = useParams<{ id: string }>();
  const { isAdmin } = useAuth();
  const [hours, setHours] = useState(1);
  const [serviceError, setServiceError] = useState<string>();
  const device = useQuery(() => api<Device>(`/devices/${id}`), [id]);
  const services = useQuery(() => api<Service[]>(`/devices/${id}/services`), [id]);
  const interfaces = useQuery(() => api<NetInterface[]>(`/devices/${id}/interfaces`), [id]);
  const containers = useQuery(() => api<ContainerInfo[]>(`/devices/${id}/containers`), [id]);
  const incidents = useQuery(() => api<Page<Incident>>(`/incidents${qs({ device_id: id, limit: 10 })}`), [id]);
  const metric = (name: string) => api<SeriesPoint[]>(`/devices/${id}/metrics${qs({ name, hours })}`);
  const cpu = useQuery(() => metric("cpu_percent"), [id, hours]);
  const ram = useQuery(() => metric("ram_percent"), [id, hours]);
  const disk = useQuery(() => metric("disk_percent"), [id, hours]);
  const latency = useQuery(() => metric("latency_ms"), [id, hours]);
  const loss = useQuery(() => metric("packet_loss_percent"), [id, hours]);
  const tin = useQuery(() => metric("traffic_in_bps"), [id, hours]);
  const tout = useQuery(() => metric("traffic_out_bps"), [id, hours]);

  async function addService(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    setServiceError(undefined);
    try {
      await api(`/devices/${id}/services`, { method: "POST", body: { name: String(f.get("name")), port: Number(f.get("port")) } });
      form.reset();
      await services.reload();
    } catch (e) { setServiceError(e instanceof Error ? e.message : "Failed"); }
  }

  const d = device.data;
  if (!d) return <ErrorNote message={device.error ?? "Loading…"} />;
  const points = (q: { data?: SeriesPoint[] }) => q.data ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/devices" className="text-xs text-sky-400 hover:underline">← Devices</Link>
        <h1 className="text-lg font-semibold">{d.name}</h1>
        <SourceBadge source={d.data_source} />
        <StatusDot status={d.status} disabled={!d.monitoring_enabled} />
        {d.worst_severity && <SeverityBadge severity={d.worst_severity} />}
      </div>

      <div className="grid gap-3 lg:grid-cols-3">
        <Panel title="Details">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-slate-500">IP address</dt><dd className="font-mono">{d.ip_address}</dd>
            <dt className="text-slate-500">Type</dt><dd className="capitalize">{typeLabel(d.device_type)}</dd>
            <dt className="text-slate-500">OS</dt><dd>{d.operating_system ?? "—"}</dd>
            <dt className="text-slate-500">Location</dt><dd>{d.location ?? "—"}</dd>
            <dt className="text-slate-500">Uptime</dt><dd>{fmtUptime(d.uptime_seconds)}</dd>
            <dt className="text-slate-500">Last check</dt><dd>{timeAgo(d.last_checked_at)}</dd>
            <dt className="text-slate-500">Latency</dt><dd>{d.latency_ms == null ? "—" : `${d.latency_ms.toFixed(1)} ms`}</dd>
            <dt className="text-slate-500">Packet loss</dt><dd>{d.packet_loss_percent == null ? "—" : `${d.packet_loss_percent.toFixed(0)}%`}</dd>
            <dt className="text-slate-500">CPU</dt><dd><Meter value={d.cpu_percent} /></dd>
            <dt className="text-slate-500">RAM</dt><dd><Meter value={d.ram_percent} /></dd>
            <dt className="text-slate-500">Disk</dt><dd><Meter value={d.disk_percent} /></dd>
          </dl>
        </Panel>
        <Panel title="Check status">
          {Object.keys(d.check_status).length === 0 ? <Empty>No check has run yet.</Empty> : (
            <ul className="space-y-1.5 text-sm">
              {Object.entries(d.check_status).map(([name, s]) => (
                <li key={name}>
                  <span className={`mr-2 inline-block rounded px-1.5 text-[11px] font-semibold uppercase ${s.ok ? "bg-emerald-500/15 text-emerald-300" : s.pending ? "bg-amber-400/15 text-amber-300" : "bg-red-500/15 text-red-300"}`}>
                    {s.ok ? "ok" : s.pending ? "pending" : "failed"}
                  </span>
                  <span className="uppercase text-slate-400">{name}</span> <span className="text-slate-300">{s.message}</span>
                </li>
              ))}
            </ul>
          )}
          {d.data_source === "real" && <p className="mt-2 text-xs text-slate-500">Optional checks: {d.checks.length ? d.checks.join(", ") : "none (ICMP only)"}</p>}
        </Panel>
        <Panel title="Monitored services" actions={null}>
          <ErrorNote message={serviceError} />
          {(services.data?.length ?? 0) === 0 ? <Empty>No TCP services monitored.</Empty> : (
            <ul className="divide-y divide-slate-800 text-sm">
              {services.data!.map((s) => (
                <li key={s.id} className="flex items-center justify-between py-1.5">
                  <span><span className={`mr-2 inline-block h-2.5 w-2.5 rounded-full ${s.status === "up" ? "bg-emerald-400" : s.status === "down" ? "bg-red-500" : "bg-slate-500"}`} />{s.name} <span className="font-mono text-xs text-slate-500">:{s.port}</span> <span className="text-xs text-slate-500">{s.status}</span></span>
                  {isAdmin && <Button onClick={async () => { await api(`/devices/${id}/services/${s.id}`, { method: "DELETE" }); await services.reload(); }}>Remove</Button>}
                </li>
              ))}
            </ul>
          )}
          {isAdmin && (
            <form onSubmit={addService} className="mt-3 flex gap-2">
              <input name="name" placeholder="name" aria-label="Service name" className={inputClass} required />
              <input name="port" type="number" min={1} max={65535} placeholder="port" aria-label="Port" className={`${inputClass} w-24`} required />
              <Button variant="primary" type="submit">Add</Button>
            </form>
          )}
        </Panel>
      </div>

      <div className="flex items-center justify-end">
        <div role="group" aria-label="Time range" className="flex overflow-hidden rounded border border-slate-700 text-xs">
          {RANGES.map((r) => (
            <button key={r.h} onClick={() => setHours(r.h)} aria-pressed={hours === r.h} className={`px-2.5 py-1 ${hours === r.h ? "bg-slate-700 text-white" : "text-slate-400 hover:bg-slate-800"}`}>{r.label}</button>
          ))}
        </div>
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <Panel title="CPU, RAM and disk"><TimeChart hours={hours} series={[
          { label: "CPU", color: COLORS.cpu, points: points(cpu) }, { label: "RAM", color: COLORS.ram, points: points(ram) }, { label: "Disk", color: "#94a3b8", points: points(disk) }]} /></Panel>
        <Panel title="Traffic"><TimeChart hours={hours} unit="bps" area series={[
          { label: "In", color: COLORS.in, points: points(tin) }, { label: "Out", color: COLORS.out, points: points(tout) }]} /></Panel>
        <Panel title="Latency"><TimeChart hours={hours} unit="ms" series={[{ label: "Latency", color: COLORS.latency, points: points(latency) }]} /></Panel>
        <Panel title="Packet loss"><TimeChart hours={hours} series={[{ label: "Loss", color: COLORS.loss, points: points(loss) }]} /></Panel>
      </div>

      {(interfaces.data?.length ?? 0) > 0 && (
        <Panel title="Network interfaces">
          <table className="w-full text-sm">
            <thead><tr>{["Interface", "State", "Speed", "In", "Out"].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-800">
              {interfaces.data!.map((i) => (
                <tr key={i.if_index}><td className={tdClass}>{i.name}</td><td className={`${tdClass} ${i.oper_status === "up" ? "text-emerald-300" : "text-slate-400"}`}>{i.oper_status}</td>
                  <td className={tdClass}>{i.speed_mbps ? `${i.speed_mbps} Mbit/s` : "—"}</td><td className={`${tdClass} font-mono`}>{fmtBps(i.in_bps)}</td><td className={`${tdClass} font-mono`}>{fmtBps(i.out_bps)}</td></tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
      {(containers.data?.length ?? 0) > 0 && (
        <Panel title="Docker containers">
          <table className="w-full text-sm">
            <thead><tr>{["Name", "Image", "State", "Status"].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-800">
              {containers.data!.map((c) => (
                <tr key={c.container_id}><td className={tdClass}>{c.name}</td><td className={`${tdClass} font-mono text-xs`}>{c.image}</td>
                  <td className={`${tdClass} ${c.state === "running" ? "text-emerald-300" : "text-amber-300"}`}>{c.state}</td><td className={`${tdClass} text-slate-400`}>{c.status_text}</td></tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
      <Panel title="Recent incidents">
        {(incidents.data?.items.length ?? 0) === 0 ? <Empty>No incidents for this device.</Empty> : (
          <table className="w-full text-sm"><tbody className="divide-y divide-slate-800">
            {incidents.data!.items.map((i) => (
              <tr key={i.id}><td className={tdClass}><SeverityBadge severity={i.severity} /></td><td className={tdClass}>{i.title}</td>
                <td className={`${tdClass} capitalize text-slate-400`}>{i.status}</td><td className={`${tdClass} text-xs text-slate-500`}>{timeAgo(i.opened_at)}</td></tr>
            ))}
          </tbody></table>
        )}
      </Panel>
    </div>
  );
}
