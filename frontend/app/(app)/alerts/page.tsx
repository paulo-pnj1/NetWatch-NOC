"use client";

import { useState } from "react";
import { Button, Empty, ErrorNote, Panel, SeverityBadge, SourceBadge, inputClass, tdClass, thClass, timeAgo } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useQuery } from "@/lib/live";
import { sourceParam, useSource } from "@/lib/source";
import { SEVERITIES, type Alert, type Page } from "@/lib/types";

export default function AlertsPage() {
  const { source } = useSource();
  const ds = sourceParam(source);
  const [status, setStatus] = useState("active,acknowledged");
  const [severity, setSeverity] = useState("");
  const [error, setError] = useState<string>();
  const { data, error: loadError, reload } = useQuery(
    () => api<Page<Alert>>(`/alerts${qs({ status: status ? status.split(",") : undefined, severity: severity || undefined, data_source: ds, limit: 100 })}`),
    [status, severity, ds],
  );

  async function act(id: number, action: "acknowledge" | "resolve") {
    setError(undefined);
    try { await api(`/alerts/${id}/${action}`, { method: "POST" }); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }

  return (
    <Panel title={`Alerts (${data?.total ?? 0})`}>
      <ErrorNote message={loadError ?? error} />
      <div className="mb-3 flex flex-wrap gap-2">
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className={`${inputClass} !w-auto`}>
          <option value="active,acknowledged">Unresolved</option><option value="active">Active</option><option value="acknowledged">Acknowledged</option><option value="resolved">Resolved (history)</option><option value="">All</option>
        </select>
        <select aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)} className={`${inputClass} !w-auto`}>
          <option value="">Any severity</option>{SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </div>
      {(data?.items.length ?? 0) === 0 ? <Empty>No alerts.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead><tr>{["Severity", "Alert", "Device", "Status", "Raised", "Handled by", ""].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-800">
            {data!.items.map((a) => (
              <tr key={a.id}>
                <td className={tdClass}><SeverityBadge severity={a.severity} /></td>
                <td className={tdClass}>{a.message}</td>
                <td className={tdClass}>{a.device_name} <SourceBadge source={a.data_source} /></td>
                <td className={`${tdClass} capitalize`}>{a.status}</td>
                <td className={`${tdClass} whitespace-nowrap text-xs text-slate-500`}>{timeAgo(a.created_at)}</td>
                <td className={`${tdClass} text-xs text-slate-400`}>{a.resolved_by ?? a.acknowledged_by ?? (a.status === "resolved" ? "system" : "—")}</td>
                <td className={`${tdClass} whitespace-nowrap text-right`}>
                  {a.status === "active" && <Button onClick={() => act(a.id, "acknowledge")}>Acknowledge</Button>}{" "}
                  {a.status !== "resolved" && <Button onClick={() => act(a.id, "resolve")}>Resolve</Button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Panel>
  );
}
