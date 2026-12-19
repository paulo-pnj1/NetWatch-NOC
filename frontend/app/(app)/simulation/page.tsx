"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, Empty, ErrorNote, Panel, SeverityBadge, SourceBadge, StatusDot, inputClass, tdClass, thClass, typeLabel } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useQuery } from "@/lib/live";
import type { Device, Page } from "@/lib/types";

type Fault = { fault: string; description: string };

export default function SimulationPage() {
  const { isAdmin } = useAuth();
  const devices = useQuery(() => api<Page<Device>>("/devices?data_source=simulated&limit=500"), []);
  const faults = useQuery(() => api<Fault[]>("/simulation/faults"), []);
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();

  async function run(action: () => Promise<string>) {
    setError(undefined);
    setMessage(undefined);
    try { setMessage(await action()); await devices.reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }
  const inject = (d: Device, fault: string | null) => run(async () => {
    const r = await api<{ alerts_created: number }>(`/simulation/devices/${d.id}/fault`, { method: "POST", body: { fault } });
    return fault ? `${d.name}: "${fault}" injected, ${r.alerts_created} new alert(s).` : `${d.name}: fault cleared. Incidents close when the condition clears.`;
  });

  const items = devices.data?.items ?? [];
  return (
    <div className="space-y-3">
      <Panel title="Demonstration environment">
        <p className="max-w-3xl text-sm text-slate-300">
          The simulated environment is a set of <SourceBadge source="simulated" /> devices with generated measurements. Nothing here is measured from real infrastructure.
          Inject a fault into a device to watch the platform detect it, raise an incident and alert, update the topology, and resolve it when you clear the fault.
          Simulated alerts are not sent to Telegram or email unless NOTIFY_SIMULATED=true.
        </p>
        {isAdmin && (
          <div className="mt-3 flex gap-2">
            <Button variant="primary" onClick={() => run(async () => { const r = await api<{ devices: number; services: number; links: number }>("/simulation/seed", { method: "POST" }); return `Created ${r.devices} devices, ${r.services} services, ${r.links} links.`; })}>Load demo environment</Button>
            <Button variant="danger" onClick={() => { if (confirm("Delete all simulated devices, incidents and alerts? Real data is not touched.")) void run(async () => { await api("/simulation", { method: "DELETE" }); return "Simulated data removed."; }); }}>Remove simulated data</Button>
          </div>
        )}
        {message && <p className="mt-3 text-sm text-emerald-300">{message}</p>}
        <div className="mt-3"><ErrorNote message={error ?? devices.error} /></div>
      </Panel>

      <Panel title="Inject a failure">
        {items.length === 0 ? <Empty>No simulated devices. {isAdmin ? "Load the demo environment above." : "Ask an administrator to load the demo environment."}</Empty> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr>{["Device", "Type", "Status", "Incident", "Active fault", "Inject"].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-800">
              {items.map((d) => (
                <tr key={d.id} className="hover:bg-slate-800/40">
                  <td className={tdClass}><Link href={`/devices/${d.id}`} className="text-sky-300 hover:underline">{d.name}</Link></td>
                  <td className={`${tdClass} capitalize`}>{typeLabel(d.device_type)}</td>
                  <td className={tdClass}><StatusDot status={d.status} /></td>
                  <td className={tdClass}>{d.worst_severity ? <SeverityBadge severity={d.worst_severity} /> : <span className="text-slate-600">—</span>}</td>
                  <td className={`${tdClass} font-mono text-xs`}>{d.simulated_fault ?? "none"}</td>
                  <td className={tdClass}>
                    <span className="inline-flex gap-1">
                      <select aria-label={`Fault for ${d.name}`} className={`${inputClass} !w-auto`} value="" onChange={(e) => e.target.value && inject(d, e.target.value)}>
                        <option value="">Choose a fault…</option>
                        {faults.data?.map((f) => <option key={f.fault} value={f.fault}>{f.fault} — {f.description}</option>)}
                      </select>
                      <Button disabled={!d.simulated_fault} onClick={() => inject(d, null)}>Clear</Button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </Panel>
    </div>
  );
}
