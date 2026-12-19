"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { DataSource, DeviceStatus, Severity } from "@/lib/types";

export const SEVERITY_STYLE: Record<Severity, { label: string; text: string; bg: string; hex: string }> = {
  critical: { label: "Critical", text: "text-red-300", bg: "bg-red-500/15 border-red-500/40", hex: "#ef4444" },
  high: { label: "High", text: "text-orange-300", bg: "bg-orange-500/15 border-orange-500/40", hex: "#f97316" },
  medium: { label: "Medium", text: "text-amber-300", bg: "bg-amber-400/15 border-amber-400/40", hex: "#fbbf24" },
  low: { label: "Low", text: "text-sky-300", bg: "bg-sky-400/15 border-sky-400/40", hex: "#38bdf8" },
  informational: { label: "Info", text: "text-slate-300", bg: "bg-slate-400/15 border-slate-400/30", hex: "#94a3b8" },
};

export const STATUS_STYLE: Record<DeviceStatus, { label: string; dot: string; hex: string }> = {
  online: { label: "Online", dot: "bg-emerald-400", hex: "#34d399" },
  offline: { label: "Offline", dot: "bg-red-500", hex: "#ef4444" },
  unknown: { label: "Unknown", dot: "bg-slate-500", hex: "#64748b" },
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEVERITY_STYLE[severity];
  return (
    <span className={`inline-block rounded border px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ${s.bg} ${s.text}`}>
      {s.label}
    </span>
  );
}

export function SourceBadge({ source }: { source: DataSource }) {
  return source === "simulated" ? (
    <span title="Generated for demonstration; not measured from real infrastructure"
      className="inline-block rounded border border-dashed border-violet-400/60 bg-violet-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-violet-300">
      Simulated
    </span>
  ) : (
    <span title="Collected from an actual monitored device"
      className="inline-block rounded border border-teal-400/50 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-teal-300">
      Real
    </span>
  );
}

export function StatusDot({ status, disabled }: { status: DeviceStatus; disabled?: boolean }) {
  const s = disabled ? { label: "Disabled", dot: "bg-slate-700" } : STATUS_STYLE[status];
  return (
    <span className="inline-flex items-center gap-2 text-xs">
      <span className={`h-2.5 w-2.5 rounded-full ${s.dot}`} aria-hidden />
      {s.label}
    </span>
  );
}

export function Panel({ title, actions, children, className = "" }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded border border-slate-800 bg-slate-900/70 ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-slate-800 px-3 py-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-3">{children}</div>
    </section>
  );
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" };
export function Button({ variant = "ghost", className = "", ...props }: ButtonProps) {
  const styles = {
    primary: "bg-sky-600 text-white hover:bg-sky-500 border-sky-500",
    ghost: "bg-slate-800/60 text-slate-200 hover:bg-slate-700 border-slate-700",
    danger: "bg-red-600/80 text-white hover:bg-red-500 border-red-500",
  }[variant];
  return (
    <button
      {...props}
      className={`rounded border px-2.5 py-1 text-xs font-medium disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}
    />
  );
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className={`mt-10 w-full rounded border border-slate-700 bg-slate-900 shadow-xl ${wide ? "max-w-2xl" : "max-w-md"}`}>
        <header className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
          <h2 className="text-sm font-semibold">{title}</h2>
          <button onClick={onClose} className="text-slate-400 hover:text-white" aria-label="Close">✕</button>
        </header>
        <div className="p-4">{children}</div>
      </div>
    </div>
  );
}

/** Utilisation bar with the number beside it. Null means nothing recent was measured. */
export function Meter({ value }: { value: number | null }) {
  if (value === null) return <span className="text-slate-600">—</span>;
  const color = value >= 90 ? "bg-red-500" : value >= 75 ? "bg-amber-400" : "bg-sky-500";
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-1.5 w-14 overflow-hidden rounded bg-slate-800">
        <span className={`block h-full ${color}`} style={{ width: `${Math.min(100, value)}%` }} />
      </span>
      <span className="w-9 text-right font-mono text-xs tabular-nums">{value.toFixed(0)}%</span>
    </span>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-3 py-8 text-center text-sm text-slate-500">{children}</div>;
}

export function ErrorNote({ message }: { message?: string }) {
  return message ? <div className="mb-3 rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">{message}</div> : null;
}

export const inputClass =
  "w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100 placeholder:text-slate-600 focus:border-sky-500 focus:outline-none";
export const labelClass = "mb-1 block text-xs font-medium text-slate-400";
export const thClass = "px-3 py-2 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500";
export const tdClass = "px-3 py-2 align-middle";

export function timeAgo(iso: string | null): string {
  if (!iso) return "never";
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return `${Math.floor(seconds)} s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86400)} d ago`;
}

export function fmtBps(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const units = ["bit/s", "kbit/s", "Mbit/s", "Gbit/s"];
  let v = value, i = 0;
  while (v >= 1000 && i < units.length - 1) { v /= 1000; i++; }
  return `${v.toFixed(v >= 100 ? 0 : 1)} ${units[i]}`;
}

export function fmtUptime(seconds: number | null): string {
  if (seconds === null) return "—";
  const d = Math.floor(seconds / 86400), h = Math.floor((seconds % 86400) / 3600);
  return d ? `${d} d ${h} h` : `${h} h ${Math.floor((seconds % 3600) / 60)} min`;
}

export const typeLabel = (t: string) => t.replace("_", " ");
