"use client";

import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Boxes, Database, FileText, FlaskConical, Import, Wand2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { api, type Lineage, type LineageNode } from "@/lib/api";
import { dateTime, sentence, shortHash } from "@/lib/format";
import { useAction, useCanEdit, useReducedMotion } from "@/lib/hooks";
import { ConfirmButton, cx, Facts, GlassPanel, StatusIndicator } from "../ui";

const LOOK: Record<LineageNode["type"], { icon: LucideIcon; tone: string; name: string }> = {
  source: { icon: Import, tone: "border-coral/55 text-coral", name: "Source" },
  transformation: { icon: Wand2, tone: "border-rose/55 text-rose", name: "Transformation" },
  version: { icon: Database, tone: "border-violet/75 text-holo", name: "Dataset version" },
  analysis: { icon: FileText, tone: "border-gold/60 text-gold", name: "Analysis" },
  experiment: { icon: FlaskConical, tone: "border-magenta/60 text-magenta", name: "Experiment" },
  model: { icon: Boxes, tone: "border-copper/65 text-copper", name: "Model" },
};

type CardNode = Node<{ node: LineageNode }, "card">;

function Card({ data, selected }: NodeProps<CardNode>) {
  const { node } = data;
  const { icon: Icon, tone } = LOOK[node.type];
  return (
    <div className={cx("w-[214px] rounded-2xl border bg-[#21122f] px-3.5 py-2.5 shadow-panel transition-colors", tone, selected && "!border-gold bg-violet-deep")}>
      <Handle type="target" position={Position.Left} className="!border-0 !bg-holo" isConnectable={false} />
      <div className="flex items-center gap-2.5">
        <Icon size={20} strokeWidth={1.6} className="shrink-0" />
        <span className="min-w-0"><span className="block truncate text-[14.5px] font-semibold text-ink">{node.label}</span><span className="block truncate text-[12.5px] text-soft">{node.detail}</span></span>
      </div>
      {node.status && <div className="mt-2"><StatusIndicator status={node.status} /></div>}
      {node.data?.is_baseline === true && <p className="mt-1.5 text-[12.5px] font-medium text-gold">Baseline</p>}
      <Handle type="source" position={Position.Right} className="!border-0 !bg-holo" isConnectable={false} />
    </div>
  );
}
const nodeTypes = { card: Card };

/** Column = longest path from a root; rows are stacked within each column. */
export function layout(graph: Lineage): Map<string, { x: number; y: number }> {
  const parents = new Map<string, string[]>();
  for (const e of graph.edges) parents.set(e.target, [...(parents.get(e.target) ?? []), e.source]);
  const depth = new Map<string, number>();
  const visit = (id: string, trail: Set<string>): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (trail.has(id)) return 0; // Two versions can be each other's reference.
    trail.add(id);
    const value = Math.max(-1, ...(parents.get(id) ?? []).map((p) => visit(p, trail))) + 1;
    trail.delete(id);
    depth.set(id, value);
    return value;
  };
  const rank = { source: 0, transformation: 1, version: 2, analysis: 3, experiment: 4, model: 5 };
  const ordered = graph.nodes.toSorted((a, b) => rank[a.type] - rank[b.type] || a.created_at.localeCompare(b.created_at));
  const filled = new Map<number, number>();
  const result = new Map<string, { x: number; y: number }>();
  for (const node of ordered) {
    const column = visit(node.id, new Set());
    const y = filled.get(column) ?? 0;
    result.set(node.id, { x: column * 292, y });
    filled.set(column, y + (node.status || node.data?.is_baseline ? 116 : 88));
  }
  return result;
}

export function LineageGraph({ graph, height = 520 }: { graph: Lineage; height?: number }) {
  const still = useReducedMotion();
  const canEdit = useCanEdit();
  const [selected, setSelected] = useState<string | null>(null);
  const remove = useAction((id: string) => api(`/lineage-links/${id}`, { method: "DELETE" }), () => setSelected(null));
  const { nodes, edges } = useMemo(() => {
    const places = layout(graph);
    return {
      nodes: graph.nodes.map((node): CardNode => ({ id: node.id, type: "card", position: places.get(node.id)!, data: { node }, selected: node.id === selected, ariaLabel: `${LOOK[node.type].name} ${node.label}` })),
      edges: graph.edges.map((e, i): Edge => {
        const lit = selected !== null && (e.source === selected || e.target === selected);
        return { id: `${i}`, source: e.source, target: e.target, label: lit ? e.relation : undefined, animated: lit && !still, markerEnd: { type: MarkerType.ArrowClosed, color: lit ? "#ffd18a" : "#7c57a0" }, style: lit ? { stroke: "#ffd18a", strokeWidth: 2 } : e.relation === "reference for" ? { strokeDasharray: "5 5" } : undefined };
      }),
    };
  }, [graph, selected, still]);
  const node = graph.nodes.find((n) => n.id === selected);
  const relations = node ? graph.edges.filter((e) => e.source === node.id || e.target === node.id) : [];
  const name = (id: string) => graph.nodes.find((n) => n.id === id)?.label ?? id;
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_330px]">
      <GlassPanel bodyClassName="!p-0" aria-label="Lineage graph">
        <div style={{ height }} className="overflow-hidden rounded-[18px]">
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.16, maxZoom: 1 }} minZoom={0.2} maxZoom={1.6} className="dark" nodesConnectable={false} deleteKeyCode={null}
            onNodeClick={(_, n) => setSelected(n.id)} onPaneClick={() => setSelected(null)}
            onSelectionChange={({ nodes: picked }) => picked[0] && picked[0].id !== selected && setSelected(picked[0].id)}>
            <Background color="#5a3d73" gap={26} size={1.2} />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
      </GlassPanel>
      <GlassPanel title={node ? node.label : "Details"} className="self-start">
        {node ? (
          <div className="space-y-5">
            <Facts columns="grid-cols-1" items={[
              ["Kind", LOOK[node.type].name],
              ["Created", dateTime(node.created_at)],
              ...Object.entries({ filename: "File", sha256: "Content hash", schema_fingerprint: "Schema fingerprint", contract: "Contract", policy: "Policy", decision_hash: "Decision hash", uri: "Address", note: "Note" })
                .filter(([key]) => node.data?.[key])
                .map(([key, label]): [string, React.ReactNode] => [label, key.includes("hash") || key === "sha256" || key === "schema_fingerprint" ? <code key={key} className="font-mono text-[13.5px]" title={String(node.data![key])}>{shortHash(String(node.data![key]))}</code> : String(node.data![key])]),
            ]} />
            <div>
              <h3 className="mb-1.5 text-[13px] text-muted">Relationships</h3>
              <ul className="space-y-1 text-soft">{relations.map((e, i) => <li key={i}>{e.source === node.id ? `${sentence(e.relation)} ${name(e.target)}` : `${name(e.source)}: ${e.relation}`}</li>)}</ul>
            </div>
            {node.type === "analysis" && <Link href={`/reports/${node.id}`} className="btn btn-ghost btn-sm">Open the report</Link>}
            {node.type === "version" && <Link href={`/profiling?dataset=${node.data!.dataset_id}&version=${node.id}`} className="btn btn-ghost btn-sm">Open the profile</Link>}
            {node.data?.removable === true && canEdit && <ConfirmButton title="Remove this link?" message={`“${node.label}” will no longer appear in the lineage. No data is deleted.`} confirm="Remove link" onConfirm={() => remove.mutateAsync(node.id)}>Remove link</ConfirmButton>}
          </div>
        ) : (
          <div className="space-y-4 text-soft">
            <p>Select a node to see where it came from and what used it.</p>
            <ul className="space-y-2">{Object.values(LOOK).map(({ icon: Icon, tone, name }) => <li key={name} className="flex items-center gap-2.5"><Icon size={17} className={tone.split(" ")[1]} /> {name}</li>)}</ul>
            <p>A dashed line marks the reference of a comparison.</p>
          </div>
        )}
      </GlassPanel>
    </div>
  );
}
