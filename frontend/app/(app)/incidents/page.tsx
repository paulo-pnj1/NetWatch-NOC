"use client";

import { useState, type FormEvent } from "react";
import { Button, Empty, ErrorNote, Modal, Panel, SeverityBadge, SourceBadge, inputClass, labelClass, tdClass, thClass, timeAgo } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useQuery } from "@/lib/live";
import { sourceParam, useSource } from "@/lib/source";
import { SEVERITIES, type Device, type Incident, type Page, type Severity } from "@/lib/types";

const STATUSES = ["open", "acknowledged", "resolved"] as const;

export default function IncidentsPage() {
  const { source } = useSource();
  const ds = sourceParam(source);
  const [statuses, setStatuses] = useState<string[]>(["open", "acknowledged"]);
  const [severity, setSeverity] = useState("");
  const [selected, setSelected] = useState<Incident | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string>();
  const [notes, setNotes] = useState("");

  const { data, error: loadError, reload } = useQuery(
    () => api<Page<Incident>>(`/incidents${qs({ status: statuses, severity: severity || undefined, data_source: ds, limit: 100 })}`),
    [statuses.join(","), severity, ds],
  );
  const current = data?.items.find((i) => i.id === selected?.id) ?? selected;

  async function act(path: string, body?: unknown) {
    setError(undefined);
    try {
      const updated = await api<Incident>(path, { method: "POST", body });
      setSelected(updated);
      setNotes("");
      await reload();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }

  return (
    <div className="grid gap-3 xl:grid-cols-[1fr_24rem]">
      <Panel title={`Incidents (${data?.total ?? 0})`} actions={<Button variant="primary" onClick={() => setCreating(true)}>New incident</Button>}>
        <ErrorNote message={loadError} />
        <div className="mb-3 flex flex-wrap items-center gap-3 text-xs">
          {STATUSES.map((s) => (
            <label key={s} className="inline-flex items-center gap-1.5 capitalize">
              <input type="checkbox" checked={statuses.includes(s)} onChange={(e) => setStatuses((cur) => (e.target.checked ? [...cur, s] : cur.filter((x) => x !== s)))} /> {s}
            </label>
          ))}
          <select aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)} className={`${inputClass} !w-auto`}>
            <option value="">Any severity</option>{SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        {(data?.items.length ?? 0) === 0 ? <Empty>No incidents match.</Empty> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr>{["Severity", "Incident", "Device", "Status", "Opened"].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-800">
              {data!.items.map((i) => (
                <tr key={i.id} onClick={() => setSelected(i)} className={`cursor-pointer hover:bg-slate-800/40 ${current?.id === i.id ? "bg-slate-800/60" : ""}`}>
                  <td className={tdClass}><SeverityBadge severity={i.severity} /></td>
                  <td className={tdClass}>{i.title}</td>
                  <td className={tdClass}>{i.device_name} <SourceBadge source={i.data_source} /></td>
                  <td className={`${tdClass} capitalize`}>{i.status}</td>
                  <td className={`${tdClass} whitespace-nowrap text-xs text-slate-500`}>{timeAgo(i.opened_at)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </Panel>

      <Panel title={current ? `Incident #${current.id}` : "Details"}>
        {!current ? <Empty>Select an incident.</Empty> : (
          <div className="space-y-3 text-sm">
            <ErrorNote message={error} />
            <div className="flex items-center gap-2"><SeverityBadge severity={current.severity} /><SourceBadge source={current.data_source} /><span className="capitalize text-slate-400">{current.status}</span></div>
            <div className="font-medium">{current.title}</div>
            <p className="text-slate-300">{current.description}</p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
              <dt className="text-slate-500">Device</dt><dd>{current.device_name}</dd>
              <dt className="text-slate-500">Rule</dt><dd>{current.rule ?? "manual"}</dd>
              <dt className="text-slate-500">Opened</dt><dd>{new Date(current.opened_at).toLocaleString()}</dd>
              {current.acknowledged_at && (<><dt className="text-slate-500">Acknowledged</dt><dd>{new Date(current.acknowledged_at).toLocaleString()} by {current.acknowledged_by ?? "system"}</dd></>)}
              {current.resolved_at && (<><dt className="text-slate-500">Resolved</dt><dd>{new Date(current.resolved_at).toLocaleString()} by {current.resolved_by ?? "system"}</dd></>)}
            </dl>
            {current.resolution_notes && <div className="rounded border border-slate-700 bg-slate-950 p-2 text-xs"><div className="mb-1 text-slate-500">Resolution notes</div>{current.resolution_notes}</div>}
            {current.status !== "resolved" && (
              <div className="space-y-2 border-t border-slate-800 pt-3">
                {current.status === "open" && <Button onClick={() => act(`/incidents/${current.id}/acknowledge`)}>Acknowledge</Button>}
                <label className={labelClass} htmlFor="notes">Resolution notes</label>
                <textarea id="notes" value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} className={inputClass} placeholder="What was done?" />
                <Button variant="primary" disabled={notes.trim().length < 3} onClick={() => act(`/incidents/${current.id}/resolve`, { resolution_notes: notes })}>Resolve</Button>
                {current.rule && <p className="text-xs text-slate-500">If the condition is still present, detection will open a new incident on the next check.</p>}
              </div>
            )}
          </div>
        )}
      </Panel>
      {creating && <NewIncident onClose={() => setCreating(false)} onCreated={reload} />}
    </div>
  );
}

function NewIncident({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const devices = useQuery(() => api<Page<Device>>("/devices?limit=500"), []);
  const [error, setError] = useState<string>();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    try {
      await api("/incidents", { method: "POST", body: { device_id: Number(f.get("device")), title: f.get("title"), description: f.get("description"), severity: f.get("severity") as Severity } });
      onCreated();
      onClose();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }
  return (
    <Modal title="New incident" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <ErrorNote message={error} />
        <div><label className={labelClass} htmlFor="device">Device</label>
          <select id="device" name="device" className={inputClass} required>{devices.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.data_source})</option>)}</select></div>
        <div><label className={labelClass} htmlFor="severity">Severity</label>
          <select id="severity" name="severity" defaultValue="medium" className={inputClass}>{SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
        <div><label className={labelClass} htmlFor="title">Title</label><input id="title" name="title" className={inputClass} required minLength={3} /></div>
        <div><label className={labelClass} htmlFor="description">Description</label><textarea id="description" name="description" rows={3} className={inputClass} required minLength={3} /></div>
        <div className="flex justify-end gap-2"><Button type="button" onClick={onClose}>Cancel</Button><Button variant="primary" type="submit">Create</Button></div>
      </form>
    </Modal>
  );
}
