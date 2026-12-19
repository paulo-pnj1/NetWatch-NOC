"use client";

import { useState, type FormEvent } from "react";
import { Button, Empty, ErrorNote, Panel, inputClass, labelClass, tdClass, thClass } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useQuery } from "@/lib/live";
import type { AuditEntry, Role, SystemStatus, Thresholds, User } from "@/lib/types";

const TABS = ["System", "Thresholds", "Account", "Users", "Audit log"] as const;
type Tab = (typeof TABS)[number];

export default function AdminPage() {
  const { isAdmin } = useAuth();
  const [tab, setTab] = useState<Tab>("System");
  const tabs = TABS.filter((t) => isAdmin || !["Users", "Audit log"].includes(t));
  return (
    <div className="space-y-3">
      <div role="tablist" className="flex gap-1 border-b border-slate-800">
        {tabs.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`px-3 py-1.5 text-sm ${tab === t ? "border-b-2 border-sky-400 text-sky-200" : "text-slate-400 hover:text-slate-100"}`}>{t}</button>
        ))}
      </div>
      {tab === "System" && <SystemTab />}
      {tab === "Thresholds" && <ThresholdsTab />}
      {tab === "Account" && <AccountTab />}
      {tab === "Users" && isAdmin && <UsersTab />}
      {tab === "Audit log" && isAdmin && <AuditTab />}
    </div>
  );
}

function SystemTab() {
  const { isAdmin } = useAuth();
  const { data, error } = useQuery(() => api<SystemStatus>("/system/status"), []);
  const [result, setResult] = useState<string>();
  const [testError, setTestError] = useState<string>();
  const tone = (s: string) => (s === "configured" || s === "running" ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-400/15 text-amber-300");
  return (
    <div className="space-y-3">
      <ErrorNote message={error} />
      <Panel title="Collector">
        {data && <div className="flex items-center gap-3 text-sm"><span className={`rounded px-2 py-0.5 text-xs font-semibold uppercase ${data.collector.status === "running" ? tone("running") : "bg-red-500/15 text-red-300"}`}>{data.collector.status}</span>{data.collector.detail}</div>}
      </Panel>
      <Panel title="Integrations" actions={isAdmin && (
        <Button onClick={async () => { setResult(undefined); setTestError(undefined); try { const r = await api<Record<string, string>>("/system/notifications/test", { method: "POST" }); setResult(Object.entries(r).map(([k, v]) => `${k}: ${v}`).join(" · ")); } catch (e) { setTestError(e instanceof Error ? e.message : "Failed"); } }}>Send test notification</Button>)}>
        <ErrorNote message={testError} />
        {result && <p className="mb-2 text-xs text-slate-300">{result}</p>}
        <ul className="divide-y divide-slate-800 text-sm">
          {data?.integrations.map((i) => (
            <li key={i.name} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>{i.name}</span>
              <span className="flex items-center gap-3"><span className="text-xs text-slate-400">{i.detail}</span><span className={`rounded px-2 py-0.5 text-[11px] font-semibold uppercase ${tone(i.status)}`}>{i.status}</span></span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

const THRESHOLD_FIELDS: { key: keyof Thresholds; label: string; unit: string }[] = [
  { key: "cpu_percent", label: "CPU utilization", unit: "%" }, { key: "ram_percent", label: "RAM utilization", unit: "%" },
  { key: "disk_percent", label: "Disk usage", unit: "%" }, { key: "latency_ms", label: "Network latency", unit: "ms" },
  { key: "packet_loss_percent", label: "Packet loss", unit: "%" },
];

function ThresholdsTab() {
  const { isAdmin } = useAuth();
  const { data, reload } = useQuery(() => api<Thresholds>("/system/thresholds"), []);
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const body = Object.fromEntries(THRESHOLD_FIELDS.map((t) => [t.key, Number(f.get(t.key))]));
    setError(undefined);
    try { await api("/system/thresholds", { method: "PUT", body }); setMessage("Saved. New values apply from the next check."); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }
  return (
    <Panel title="Detection thresholds">
      <ErrorNote message={error} />
      {data && (
        <form key={JSON.stringify(data)} onSubmit={save} className="grid max-w-xl gap-3 sm:grid-cols-2">
          {THRESHOLD_FIELDS.map((t) => (
            <div key={t.key}><label className={labelClass} htmlFor={t.key}>{t.label} above ({t.unit})</label>
              <input id={t.key} name={t.key} type="number" step="any" defaultValue={data[t.key]} disabled={!isAdmin} className={inputClass} /></div>
          ))}
          <div className="sm:col-span-2">{isAdmin ? <Button variant="primary" type="submit">Save</Button> : <p className="text-xs text-slate-500">Only administrators can change thresholds.</p>}{message && <span className="ml-3 text-xs text-emerald-300">{message}</span>}</div>
        </form>
      )}
    </Panel>
  );
}

function AccountTab() {
  const { user } = useAuth();
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    setError(undefined); setMessage(undefined);
    try { await api("/auth/change-password", { method: "POST", body: { current_password: f.get("current"), new_password: f.get("next") } }); form.reset(); setMessage("Password changed."); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }
  return (
    <Panel title={`Account: ${user.username}`}>
      <ErrorNote message={error} />
      <form onSubmit={submit} className="max-w-sm space-y-3">
        <div><label className={labelClass} htmlFor="current">Current password</label><input id="current" name="current" type="password" autoComplete="current-password" className={inputClass} required /></div>
        <div><label className={labelClass} htmlFor="next">New password (12+ characters)</label><input id="next" name="next" type="password" autoComplete="new-password" minLength={12} className={inputClass} required /></div>
        <Button variant="primary" type="submit">Change password</Button>{message && <span className="ml-3 text-xs text-emerald-300">{message}</span>}
      </form>
    </Panel>
  );
}

function UsersTab() {
  const { user: me } = useAuth();
  const { data, reload } = useQuery(() => api<User[]>("/users"), []);
  const [error, setError] = useState<string>();
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    setError(undefined);
    try { await api("/users", { method: "POST", body: { username: f.get("username"), password: f.get("password"), role: f.get("role") } }); form.reset(); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }
  const patch = async (u: User, body: object) => { setError(undefined); try { await api(`/users/${u.id}`, { method: "PATCH", body }); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); } };
  return (
    <div className="grid gap-3 lg:grid-cols-[1fr_20rem]">
      <Panel title="Users">
        <ErrorNote message={error} />
        <table className="w-full text-sm">
          <thead><tr>{["User", "Role", "State", ""].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-800">
            {data?.map((u) => (
              <tr key={u.id}>
                <td className={tdClass}>{u.username}{u.id === me.id && <span className="ml-2 text-xs text-slate-500">(you)</span>}</td>
                <td className={tdClass}><select aria-label={`Role of ${u.username}`} value={u.role} onChange={(e) => patch(u, { role: e.target.value as Role })} className={`${inputClass} !w-auto`}><option value="administrator">administrator</option><option value="operator">operator</option></select></td>
                <td className={tdClass}>{u.is_active ? "active" : "disabled"}</td>
                <td className={`${tdClass} text-right`}><span className="inline-flex gap-1">
                  <Button onClick={() => patch(u, { is_active: !u.is_active })}>{u.is_active ? "Disable" : "Enable"}</Button>
                  <Button onClick={() => { const p = prompt(`New password for ${u.username} (12+ characters)`); if (p) void patch(u, { password: p }); }}>Reset password</Button>
                </span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <Panel title="Add user">
        <form onSubmit={create} className="space-y-3">
          <div><label className={labelClass} htmlFor="nu">User name</label><input id="nu" name="username" className={inputClass} required /></div>
          <div><label className={labelClass} htmlFor="np">Password (12+ characters)</label><input id="np" name="password" type="password" minLength={12} autoComplete="new-password" className={inputClass} required /></div>
          <div><label className={labelClass} htmlFor="nr">Role</label><select id="nr" name="role" defaultValue="operator" className={inputClass}><option value="operator">operator</option><option value="administrator">administrator</option></select></div>
          <Button variant="primary" type="submit">Create user</Button>
        </form>
      </Panel>
    </div>
  );
}

function AuditTab() {
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error } = useQuery(() => api<{ total: number; items: AuditEntry[] }>(`/audit-logs${qs({ action, limit: 25, offset })}`), [action, offset]);
  return (
    <Panel title={`Audit log (${data?.total ?? 0})`}>
      <ErrorNote message={error} />
      <div className="mb-3"><input aria-label="Filter by action" placeholder="Action prefix, e.g. device or auth" value={action} onChange={(e) => { setAction(e.target.value); setOffset(0); }} className={`${inputClass} max-w-xs`} /></div>
      {(data?.items.length ?? 0) === 0 ? <Empty>No entries.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead><tr>{["Time", "User", "Action", "Target", "Details", "From"].map((h) => <th key={h} className={thClass}>{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-800">
            {data!.items.map((e) => (
              <tr key={e.id}>
                <td className={`${tdClass} whitespace-nowrap text-xs text-slate-400`}>{new Date(e.created_at).toLocaleString()}</td>
                <td className={tdClass}>{e.username ?? "system"}</td><td className={`${tdClass} font-mono text-xs`}>{e.action}</td>
                <td className={`${tdClass} text-xs`}>{e.target_type ? `${e.target_type} #${e.target_id}` : "—"}</td>
                <td className={`${tdClass} max-w-xs truncate font-mono text-xs text-slate-500`} title={JSON.stringify(e.details)}>{e.details ? JSON.stringify(e.details) : ""}</td>
                <td className={`${tdClass} font-mono text-xs text-slate-500`}>{e.ip_address ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      <div className="mt-3 flex gap-2"><Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Newer</Button><Button disabled={!data || offset + 25 >= data.total} onClick={() => setOffset(offset + 25)}>Older</Button></div>
    </Panel>
  );
}
