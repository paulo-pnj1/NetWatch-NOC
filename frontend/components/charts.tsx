"use client";

import { Area, AreaChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { SeriesPoint } from "@/lib/types";
import { Empty, fmtBps } from "./ui";

export const COLORS = { cpu: "#38bdf8", ram: "#a78bfa", in: "#34d399", out: "#fbbf24", latency: "#f472b6", loss: "#fb7185" };


const clock = (iso: string, hours: number) => {
  const d = new Date(iso);
  return hours > 24 ? d.toLocaleDateString([], { day: "2-digit", month: "short" }) + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
};

type Props = {
  title?: string;
  /** Each entry pairs a series with the field to plot from it. */
  series: { label: string; color: string; points: SeriesPoint[]; field?: "avg" | "max" | "sum" }[];
  hours: number;
  unit?: "%" | "ms" | "bps";
  area?: boolean;
  height?: number;
  domainMax?: number;
};

/** Merges several series on the time axis. */
function merge(series: Props["series"]) {
  const rows = new Map<string, Record<string, number | string | null>>();
  series.forEach((s, i) => {
    for (const p of s.points) {
      const row = rows.get(p.t) ?? { t: p.t };
      row[`s${i}`] = p[s.field ?? "avg"] ?? null;
      rows.set(p.t, row);
    }
  });
  return [...rows.values()].sort((a, b) => String(a.t).localeCompare(String(b.t)));
}

export function TimeChart({ series, hours, unit = "%", area, height = 190, domainMax }: Props) {
  const data = merge(series);
  if (data.length < 2) return <Empty>Not enough data yet.</Empty>;
  const format = (v: number) => (unit === "bps" ? fmtBps(v) : unit === "ms" ? `${v.toFixed(1)} ms` : `${v.toFixed(0)}%`);
  const common = (
    <>
      <CartesianGrid stroke="#1e293b" vertical={false} />
      <XAxis dataKey="t" tickFormatter={(v) => clock(v, hours)} stroke="#475569" tick={{ fontSize: 11, fill: "#64748b" }} minTickGap={40} />
      <YAxis stroke="#475569" tick={{ fontSize: 11, fill: "#64748b" }} width={unit === "bps" ? 84 : 44}
        tickFormatter={(v) => (unit === "bps" ? fmtBps(v) : unit === "%" ? `${v}%` : `${v}`)}
        domain={unit === "%" ? [0, domainMax ?? 100] : [0, "auto"]} allowDataOverflow />
      <Tooltip
        contentStyle={{ background: "#0f172a", border: "1px solid #334155", borderRadius: 4, fontSize: 12 }}
        labelFormatter={(v) => new Date(String(v)).toLocaleString()}
        formatter={(v) => (typeof v === "number" ? format(v) : String(v))} />
      {series.length > 1 && <Legend wrapperStyle={{ fontSize: 11 }} />}
    </>
  );
  return (
    <div role="img" aria-label={series.map((s) => s.label).join(", ") + " over time"}>
      <ResponsiveContainer width="100%" height={height}>
        {area ? (
          <AreaChart data={data}>
            {common}
            {series.map((s, i) => (
              <Area key={s.label} type="monotone" dataKey={`s${i}`} name={s.label} stroke={s.color} fill={s.color} fillOpacity={0.15} strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls />
            ))}
          </AreaChart>
        ) : (
          <LineChart data={data}>
            {common}
            {series.map((s, i) => (
              <Line key={s.label} type="monotone" dataKey={`s${i}`} name={s.label} stroke={s.color} strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls />
            ))}
          </LineChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
