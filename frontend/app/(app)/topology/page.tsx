"use client";

import "@xyflow/react/dist/style.css";
import { Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow, applyNodeChanges, type Edge, type Node, type NodeChange, type NodeProps } from "@xyflow/react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Button, Empty, ErrorNote, Panel, SeverityBadge, SourceBadge, STATUS_STYLE, SEVERITY_STYLE, typeLabel } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useQuery } from "@/lib/live";
import { sourceParam, useSource } from "@/lib/source";
import type { DeviceType, Topology } from "@/lib/types";

type NodeData = Topology["nodes"][number] & Record<string, unknown>;
const TIER: Record<DeviceType, number> = { firewall: 0, router: 1, switch: 2, linux_server: 3, windows_server: 3, docker_host: 3, workstation: 3 };
const PER_ROW = 5;
const GLYPH: Record<DeviceType, string> = { firewall: "FW", router: "RT", switch: "SW", linux_server: "LX", windows_server: "WS", docker_host: "DK", workstation: "PC" };

function DeviceNode({ data, selected }: NodeProps<Node<NodeData>>) {
  const style = data.monitoring_enabled ? STATUS_STYLE[data.status] : { ...STATUS_STYLE.unknown, hex: "#334155" };
  const offline = data.status === "offline";
  return (
    <div className={`w-36 rounded border-2 px-2 py-1.5 text-xs ${offline ? "bg-red-950/70" : "bg-slate-900"} ${selected ? "ring-2 ring-sky-400" : ""}`} style={{ borderColor: style.hex }}>
      <Handle type="target" position={Position.Top} className="!bg-slate-500" />
      <div className="flex items-center gap-2">
        <span className="rounded bg-slate-800 px-1 font-mono text-[10px] text-slate-300">{GLYPH[data.device_type]}</span>
        <span className="truncate font-medium text-slate-100">{data.name}</span>
      </div>
      <div className="mt-1 flex items-center justify-between">
        <span className="font-mono text-[10px] text-slate-400">{data.ip_address}</span>
        <span className="text-[10px] font-semibold uppercase" style={{ color: style.hex }}>{data.monitoring_enabled ? data.status : "paused"}</span>
      </div>
      {data.worst_severity && <span className="absolute -right-1.5 -top-1.5 h-3.5 w-3.5 rounded-full border border-slate-950" style={{ background: SEVERITY_STYLE[data.worst_severity].hex }} title={`${data.worst_severity} incident`} />}
      {data.data_source === "simulated" && <div className="mt-1 text-[9px] font-semibold uppercase tracking-wider text-violet-300">Simulated</div>}
      <Handle type="source" position={Position.Bottom} className="!bg-slate-500" />
    </div>
  );
}
const nodeTypes = { device: DeviceNode };

/** Tiered layout: firewalls on top, then routers, switches and endpoints. Children sit under their parents. */
function layout(topology: Topology): Record<number, { x: number; y: number }> {
  const tiers = new Map<number, Topology["nodes"]>();
  for (const n of topology.nodes) tiers.set(TIER[n.device_type], [...(tiers.get(TIER[n.device_type]) ?? []), n]);
  const pos: Record<number, { x: number; y: number }> = {};
  const neighbours = (id: number) => topology.links.flatMap((l) => (l.a === id ? [l.b] : l.b === id ? [l.a] : []));
  let row = 0;
  for (const tier of [...tiers.keys()].sort()) {
    const nodes = tiers.get(tier)!;
    const key = (id: number) => { const xs = neighbours(id).filter((o) => pos[o]).map((o) => pos[o].x); return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0; };
    nodes.sort((a, b) => key(a.id) - key(b.id) || a.name.localeCompare(b.name));
    // Wide tiers wrap onto several rows so the graph stays readable.
    for (let start = 0; start < nodes.length; start += PER_ROW) {
      const chunk = nodes.slice(start, start + PER_ROW);
      chunk.forEach((n, i) => { pos[n.id] = { x: (i - (chunk.length - 1) / 2) * 190, y: row * 140 }; });
      row++;
    }
  }
  return pos;
}

export default function TopologyPage() {
  const { isAdmin } = useAuth();
  const { source } = useSource();
  const ds = sourceParam(source);
  const { data, error, reload } = useQuery(() => api<Topology>(`/topology${qs({ data_source: ds })}`), [ds]);
  const [nodes, setNodes] = useState<Node<NodeData>[]>([]);
  const [selected, setSelected] = useState<{ node?: number; link?: number } | null>(null);
  const [actionError, setActionError] = useState<string>();

  const signature = data ? data.nodes.map((n) => n.id).join(",") + "|" + data.links.map((l) => l.id).join(",") : "";
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const positions = useMemo(() => (data ? layout(data) : {}), [signature]);

  // Keep React Flow's own measurements and any dragged positions; refresh only the data.
  useEffect(() => {
    setNodes((previous) => (data?.nodes ?? []).map((n) => {
      const old = previous.find((p) => p.id === String(n.id));
      return { ...old, id: String(n.id), type: "device", position: old?.position ?? positions[n.id] ?? { x: 0, y: 0 },
        data: n as NodeData, selected: selected?.node === n.id };
    }));
  }, [data, positions, selected]);

  const byId = new Map((data?.nodes ?? []).map((n) => [n.id, n]));
  const edges: Edge[] = (data?.links ?? []).map((l) => {
    const down = byId.get(l.a)?.status === "offline" || byId.get(l.b)?.status === "offline";
    const unknown = byId.get(l.a)?.status === "unknown" || byId.get(l.b)?.status === "unknown";
    const color = down ? "#ef4444" : unknown ? "#475569" : "#34d399";
    return { id: String(l.id), source: String(l.a), target: String(l.b), label: l.label ?? undefined, animated: false,
      style: { stroke: color, strokeWidth: 2, strokeDasharray: down ? "6 4" : undefined }, labelStyle: { fill: "#94a3b8", fontSize: 10 },
      labelBgStyle: { fill: "#0f172a" }, markerEnd: { type: MarkerType.ArrowClosed, color, width: 0, height: 0 }, selected: selected?.link === l.id };
  });

  function onNodesChange(changes: NodeChange<Node<NodeData>>[]) { setNodes((cur) => applyNodeChanges(changes, cur)); }
  const node = selected?.node ? byId.get(selected.node) : undefined;
  const link = selected?.link ? data?.links.find((l) => l.id === selected.link) : undefined;

  async function run(action: () => Promise<unknown>) {
    setActionError(undefined);
    try { await action(); setSelected(null); await reload(); } catch (e) { setActionError(e instanceof Error ? e.message : "Failed"); }
  }

  return (
    <div className="grid gap-3 xl:grid-cols-[1fr_20rem]">
      <Panel title="Infrastructure topology" className="min-w-0">
        <ErrorNote message={error ?? actionError} />
        {(data?.nodes.length ?? 0) === 0 ? <Empty>No devices to draw. Register devices or load the simulated demo.</Empty> : (
          <div className="h-[38rem] rounded border border-slate-800 bg-slate-950" role="img" aria-label="Network topology graph">
            <ReactFlow key={signature} nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={onNodesChange} fitView minZoom={0.3}
              nodesConnectable={isAdmin} colorMode="dark" proOptions={{ hideAttribution: true }}
              onNodeClick={(_, n) => setSelected({ node: Number(n.id) })} onEdgeClick={(_, e) => setSelected({ link: Number(e.id) })} onPaneClick={() => setSelected(null)}
              onConnect={(c) => c.source && c.target && run(() => api("/topology/links", { method: "POST", body: { a_device_id: Number(c.source), b_device_id: Number(c.target), label: "link" } }))}>
              <Background color="#1e293b" gap={24} />
              <Controls showInteractive={false} />
              {nodes.length > 24 && <MiniMap pannable zoomable nodeColor={(n) => STATUS_STYLE[(n.data as NodeData).status].hex} maskColor="rgba(2,6,23,0.7)" style={{ background: "#0f172a" }} />}
            </ReactFlow>
          </div>
        )}
        <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-400">
          {(["online", "offline", "unknown"] as const).map((s) => <span key={s} className="inline-flex items-center gap-1.5"><span className={`h-2.5 w-2.5 rounded-full ${STATUS_STYLE[s].dot}`} />{STATUS_STYLE[s].label}</span>)}
          <span>Red dashed link: an end is offline</span>
          <span>Dot on a device: open incident (colour = severity)</span>
          {isAdmin && <span>Drag from one device’s handle to another to add a link; click a link to remove it.</span>}
        </div>
      </Panel>
      <Panel title="Selection">
        {node ? (
          <div className="space-y-2 text-sm">
            <div className="flex items-center gap-2 font-medium">{node.name} <SourceBadge source={node.data_source} /></div>
            <div className="font-mono text-xs text-slate-400">{node.ip_address}</div>
            <div className="capitalize">{typeLabel(node.device_type)} · {node.monitoring_enabled ? node.status : "paused"}</div>
            {node.worst_severity && <SeverityBadge severity={node.worst_severity} />}
            <div><Link href={`/devices/${node.id}`} className="text-sky-400 hover:underline">Open device</Link></div>
          </div>
        ) : link ? (
          <div className="space-y-2 text-sm">
            <div>{byId.get(link.a)?.name} ↔ {byId.get(link.b)?.name}</div>
            {isAdmin ? <Button variant="danger" onClick={() => run(() => api(`/topology/links/${link.id}`, { method: "DELETE" }))}>Remove link</Button> : <p className="text-xs text-slate-500">Only administrators can change links.</p>}
          </div>
        ) : <Empty>Select a device or a link.</Empty>}
      </Panel>
    </div>
  );
}
