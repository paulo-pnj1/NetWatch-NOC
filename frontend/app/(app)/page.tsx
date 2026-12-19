"use client";

import Link from "next/link";
import { useState } from "react";
import { COLORS, TimeChart } from "@/components/charts";
import { Empty, ErrorNote, Meter, Panel, SeverityBadge, SourceBadge, StatusDot, tdClass, thClass, timeAgo, typeLabel } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useQuery } from "@/lib/live";
import { sourceParam, useSource } from "@/lib/source";
import { DEVICE_TYPES, type Device, type Incident, type Page, type SeriesPoint, type Summary } from "@/lib/types";

const RANGES = [{ h: 1, label: "1 h" }, { h: 6, label: "6 h" }, { h: 24, label: "24 h" }, { h: 168, label: "7 d" }];
const SERVER_TYPES = ["linux_server", "windows_server", "docker_host"];

function Tile({ label, value, tone = "text-slate-100", hint }: { label: string; value: string | number; tone?: string; hint?: string }) {
  return (
    <div className="rounded border border-slate-800 bg-slate-900/70 px-3 py-2.5">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`mt-1 font-mono text-2xl tabular-nums ${tone}`}>{value}</div>
      {hint && <div className="text-[11px] text-slate-500">{hint}</div>}
    </div>
  );
}

function useSeries(name: string, hours: number, source: string | undefined) {
  return useQuery(() => api<SeriesPoint[]>(`/dashboard/timeseries${qs({ name, hours, data_source: source })}`), [name, hours, source]);
}

export default function Dashboard() {
  const { source } = useSource();
  const ds = sourceParam(source);
  const [hours, setHours] = useState(1);
  const summary = useQuery(() => api<Summary>(`/dashboard/summary${qs({ data_source: ds })}`), [ds]);
  const devices = useQuery(() => api<Page<Device>>(`/devices${qs({ data_source: ds, limit: 500 })}`), [ds]);
  const incidents = useQuery(() => api<Page<Incident>>(`/incidents${qs({ status: ["open", "acknowledged"], data_source: ds, limit: 8 })}`), [ds]);
  const cpu = useSeries("cpu_percent", hours, ds);
  const ram = useSeries("ram_percent", hours, ds);
  const trafficIn = useSeries("traffic_in_bps", hours, ds);
  const trafficOut = useSeries("traffic_out_bps", hours, ds);
  const latency = useSeries("latency_ms", hours, ds);
  const loss = useSeries("packet_loss_percent", hours, ds);

  const s = summary.data;
  const items = devices.data?.items ?? [];
  const servers = items.filter((d) => SERVER_TYPES.includes(d.device_type));
  const availability = s?.availability_24h_percent;

  return (
    <div className="space-y-4">
      <ErrorNote message={summary.error} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Tile label="Monitored devices" value={s?.total_devices ?? "—"} hint={s?.monitoring_disabled ? `${s.monitoring_disabled} paused` : undefined} />
        <Tile label="Online" value={s?.online ?? "—"} tone="text-emerald-400" />
        <Tile label="Offline" value={s?.offline ?? "—"} tone={s?.offline ? "text-red-400" : "text-slate-100"} />
        <Tile label="Active incidents" value={s?.active_incidents ?? "—"} tone={s?.active_incidents ? "text-amber-300" : "text-slate-100"} />
        <Tile label="Critical alerts" value={s?.critical_alerts ?? "—"} tone={s?.critical_alerts ? "text-red-400" : "text-slate-100"} />
        <Tile label="Availability (24 h)" value={availability == null ? "—" : `${availability.toFixed(2)}%`}
          tone={availability != null && availability < 99 ? "text-amber-300" : "text-slate-100"} hint="ICMP checks, monitored devices" />
      </div>

      <div className="flex items-center justify-between">
        <h1 className="text-sm font-semibold uppercase tracking-wider text-slate-400">Trends (all monitored devices)</h1>
        <div role="group" aria-label="Time range" className="flex overflow-hidden rounded border border-slate-700 text-xs">
          {RANGES.map((r) => (
            <button key={r.h} onClick={() => setHours(r.h)} aria-pressed={hours === r.h}
              className={`px-2.5 py-1 ${hours === r.h ? "bg-slate-700 text-white" : "text-slate-400 hover:bg-slate-800"}`}>{r.label}</button>
          ))}
        </div>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <Panel title="CPU and RAM utilization (average)">
          <TimeChart hours={hours} series={[
            { label: "CPU", color: COLORS.cpu, points: cpu.data ?? [] },
            { label: "RAM", color: COLORS.ram, points: ram.data ?? [] },
          ]} />
        </Panel>
        <Panel title="Network traffic (total)">
          <TimeChart hours={hours} unit="bps" area series={[
            { label: "In", color: COLORS.in, points: trafficIn.data ?? [], field: "sum" },
            { label: "Out", color: COLORS.out, points: trafficOut.data ?? [], field: "sum" },
          ]} />
        </Panel>
        <Panel title="Latency (average across devices)">
          <TimeChart hours={hours} unit="ms" series={[{ label: "Latency", color: COLORS.latency, points: latency.data ?? [] }]} />
        </Panel>
        <Panel title="Packet loss (average across devices)">
          <TimeChart hours={hours} series={[{ label: "Loss", color: COLORS.loss, points: loss.data ?? [] }]} domainMax={100} />
        </Panel>
      </div>

      <div className="grid gap-3 xl:grid-cols-3">
        <Panel title="Server health" className="xl:col-span-2">
          {servers.length === 0 ? <Empty>No servers match this filter.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr><th className={thClass}>Server</th><th className={thClass}>Status</th><th className={thClass}>CPU</th><th className={thClass}>RAM</th><th className={thClass}>Disk</th><th className={thClass}>Incident</th></tr></thead>
                <tbody className="divide-y divide-slate-800">
                  {servers.map((d) => (
                    <tr key={d.id} className="hover:bg-slate-800/40">
                      <td className={tdClass}><Link href={`/devices/${d.id}`} className="text-sky-300 hover:underline">{d.name}</Link>{" "}<SourceBadge source={d.data_source} /></td>
                      <td className={tdClass}><StatusDot status={d.status} disabled={!d.monitoring_enabled} /></td>
                      <td className={tdClass}><Meter value={d.cpu_percent} /></td>
                      <td className={tdClass}><Meter value={d.ram_percent} /></td>
                      <td className={tdClass}><Meter value={d.disk_percent} /></td>
                      <td className={tdClass}>{d.worst_severity ? <SeverityBadge severity={d.worst_severity} /> : <span className="text-slate-600">—</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Infrastructure status">
          <ul className="space-y-1.5 text-sm">
            {DEVICE_TYPES.map((type) => {
              const group = items.filter((d) => d.device_type === type);
              if (!group.length) return null;
              const bad = group.filter((d) => d.status === "offline").length;
              return (
                <li key={type} className="flex items-center justify-between">
                  <span className="capitalize">{typeLabel(type)}s</span>
                  <span className="font-mono text-xs tabular-nums">
                    <span className="text-emerald-400">{group.filter((d) => d.status === "online").length}</span>
                    <span className="text-slate-600"> / {group.length}</span>
                    {bad > 0 && <span className="ml-2 text-red-400">{bad} down</span>}
                  </span>
                </li>
              );
            })}
            {items.length === 0 && <Empty>No devices yet.</Empty>}
          </ul>
        </Panel>
      </div>

      <Panel title="Open incidents" actions={<Link href="/incidents" className="text-xs text-sky-400 hover:underline">All incidents</Link>}>
        {(incidents.data?.items.length ?? 0) === 0 ? <Empty>No open incidents.</Empty> : (
          <table className="w-full text-sm">
            <tbody className="divide-y divide-slate-800">
              {incidents.data!.items.map((i) => (
                <tr key={i.id}>
                  <td className={tdClass}><SeverityBadge severity={i.severity} /></td>
                  <td className={tdClass}>{i.title} <SourceBadge source={i.data_source} /></td>
                  <td className={`${tdClass} capitalize text-slate-400`}>{i.status}</td>
                  <td className={`${tdClass} text-right text-xs text-slate-500`}>{timeAgo(i.opened_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}
