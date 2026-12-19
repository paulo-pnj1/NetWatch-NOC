"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useLive, useQuery } from "@/lib/live";
import { sourceParam, useSource, type SourceFilter } from "@/lib/source";
import type { Summary } from "@/lib/types";

const NAV = [
  { href: "/", label: "Dashboard" },
  { href: "/devices", label: "Devices" },
  { href: "/topology", label: "Topology" },
  { href: "/incidents", label: "Incidents" },
  { href: "/alerts", label: "Alerts" },
  { href: "/simulation", label: "Simulation" },
  { href: "/admin", label: "Administration" },
];

const SOURCES: { value: SourceFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "real", label: "Real" },
  { value: "simulated", label: "Simulated" },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const { connected } = useLive();
  const { source, setSource } = useSource();
  const { data: summary } = useQuery(
    () => api<Summary>(`/dashboard/summary${qs({ data_source: sourceParam(source) })}`),
    [source],
  );
  const simulatedShown = source !== "real" && (summary?.devices_by_data_source.simulated ?? 0) > 0;
  const critical = summary?.incidents_by_severity.critical ?? 0;

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-52 shrink-0 flex-col border-r border-slate-800 bg-slate-950 md:flex">
        <div className="border-b border-slate-800 px-4 py-3">
          <div className="text-base font-semibold tracking-tight">NetWatch NOC</div>
          <div className="text-[11px] text-slate-500">Monitor. Detect. Respond.</div>
        </div>
        <nav className="flex-1 space-y-0.5 p-2 text-sm">
          {NAV.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link key={item.href} href={item.href}
                className={`block rounded px-3 py-1.5 ${active ? "bg-sky-500/15 text-sky-200" : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"}`}>
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-slate-800 p-3 text-xs text-slate-400">
          <div className="font-medium text-slate-200">{user.username}</div>
          <div className="mb-2 capitalize">{user.role}</div>
          <button onClick={logout} className="text-sky-400 hover:underline">Sign out</button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-slate-800 bg-slate-950 px-4 py-2 text-xs">
          <nav className="flex gap-3 md:hidden">
            {NAV.map((n) => <Link key={n.href} href={n.href} className="text-slate-300">{n.label}</Link>)}
          </nav>
          <div role="group" aria-label="Data source" className="flex overflow-hidden rounded border border-slate-700">
            {SOURCES.map((s) => (
              <button key={s.value} onClick={() => setSource(s.value)} aria-pressed={source === s.value}
                className={`px-2.5 py-1 ${source === s.value ? "bg-slate-700 text-white" : "text-slate-400 hover:bg-slate-800"}`}>
                {s.label}
              </button>
            ))}
          </div>
          {summary && (
            <div className="flex items-center gap-3 font-mono tabular-nums text-slate-300">
              <span>{summary.online}/{summary.total_devices} online</span>
              <span className={summary.active_incidents ? (critical ? "text-red-400" : "text-amber-300") : "text-slate-400"}>
                {summary.active_incidents} incident{summary.active_incidents === 1 ? "" : "s"}
              </span>
            </div>
          )}
          <div className="ml-auto flex items-center gap-2 text-slate-400">
            <span className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-400" : "bg-amber-400"}`} aria-hidden />
            {connected ? "Live" : "Reconnecting (polling)"}
          </div>
        </header>
        {simulatedShown && (
          <div className="border-b border-violet-500/30 bg-violet-500/10 px-4 py-1.5 text-xs text-violet-200">
            <strong>Simulated data is included.</strong> It is generated for demonstration and is not measured from real infrastructure. Switch to “Real” to hide it.
          </div>
        )}
        <main className="min-w-0 flex-1 p-4">{children}</main>
      </div>
    </div>
  );
}
