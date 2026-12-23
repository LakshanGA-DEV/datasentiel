"use client";

import { Background, Controls, Handle, MarkerType, Position, ReactFlow, useNodesInitialized, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Boxes, Database, FileText, FlaskConical, Import, Wand2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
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
      <Handle type="target" id="left" position={Position.Left} className="!border-0 !bg-holo" isConnectable={false} />
      {node.type === "version" && <Handle type="target" id="top" position={Position.Top} className="!opacity-0" isConnectable={false} />}
      <div className="flex items-center gap-2.5">
        <Icon size={20} strokeWidth={1.6} className="shrink-0" />
        <span className="min-w-0"><span className="block truncate text-[14.5px] font-semibold text-ink">{node.label}</span><span className="block truncate text-[12.5px] text-soft">{node.detail}</span></span>
      </div>
      {node.status && <div className="mt-2"><StatusIndicator status={node.status} /></div>}
      {node.data?.is_baseline === true && <p className="mt-1.5 text-[12.5px] font-medium text-gold">Baseline</p>}
      <Handle type="source" id="right" position={Position.Right} className="!border-0 !bg-holo" isConnectable={false} />
      {node.type === "version" && <Handle type="source" id="bottom" position={Position.Bottom} className="!opacity-0" isConnectable={false} />}
    </div>
  );
}
const nodeTypes = { card: Card };

/**
 * One column per kind of node, one band of rows per version. What came before a
 * version stands to its left, what used it to its right, so the graph grows
 * downwards with time instead of becoming too wide to read.
 */
export function layout(graph: Lineage): Map<string, { x: number; y: number }> {
  const rank = { source: 0, transformation: 1, version: 2, analysis: 3, experiment: 4, model: 5 };
  const nodes = graph.nodes.toSorted((a, b) => a.created_at.localeCompare(b.created_at));
  const used = [...new Set(nodes.map((n) => rank[n.type]))].toSorted((a, b) => a - b);
  const versions = nodes.filter((n) => n.type === "version");
  // "reference for" also points at an analysis, but the analysis belongs to the version it checked.
  const home = (id: string) => {
    const links = graph.edges.filter((e) => e.source === id || e.target === id).toSorted((a, b) => Number(a.relation === "reference for") - Number(b.relation === "reference for"));
    const other = links.map((e) => (e.source === id ? e.target : e.source)).find((x) => versions.some((v) => v.id === x));
    return other ?? versions[0]?.id;
  };
  const tall = (n: LineageNode) => (n.status || n.data?.is_baseline ? 116 : 88);
  const result = new Map<string, { x: number; y: number }>();
  let top = 0;
  const place = (members: LineageNode[]) => {
    const filled = new Map<number, number>();
    for (const n of members) {
      const y = filled.get(rank[n.type]) ?? 0;
      result.set(n.id, { x: used.indexOf(rank[n.type]) * 292, y: top + y });
      filled.set(rank[n.type], y + tall(n));
    }
    top += Math.max(0, ...filled.values()) + 14;
  };
  for (const version of versions) place([version, ...nodes.filter((n) => n.type !== "version" && home(n.id) === version.id)]);
  if (!versions.length) place(nodes);
  return result;
}

/** Fits the graph again when the window changes its size or the graph its content. */
function Refit({ count }: { count: number }) {
  const { fitView } = useReactFlow();
  const ready = useNodesInitialized();
  useEffect(() => {
    if (!ready) return;
    const fit = () => void fitView(FIT);
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [ready, count, fitView]);
  return null;
}
const FIT = { padding: "7%", maxZoom: 1, minZoom: 0.5 } as const;

export function LineageGraph({ graph, height = 520 }: { graph: Lineage; height?: number }) {
  const still = useReducedMotion();
  const canEdit = useCanEdit();
  const [selected, setSelected] = useState<string | null>(null);
  const remove = useAction((id: string) => api(`/lineage-links/${id}`, { method: "DELETE" }), () => setSelected(null));
  const { nodes, edges } = useMemo(() => {
    const places = layout(graph);
    const versions = new Set(graph.nodes.filter((n) => n.type === "version").map((n) => n.id));
    return {
      nodes: graph.nodes.map((node): CardNode => ({ id: node.id, type: "card", position: places.get(node.id)!, data: { node }, selected: node.id === selected, ariaLabel: `${LOOK[node.type].name} ${node.label}` })),
      edges: graph.edges.map((e, i): Edge => {
        const lit = selected !== null && (e.source === selected || e.target === selected);
        return { id: `${i}`, source: e.source, target: e.target, ...(versions.has(e.source) && versions.has(e.target) ? { sourceHandle: "bottom", targetHandle: "top" } : { sourceHandle: "right", targetHandle: "left" }), label: lit ? e.relation : undefined, animated: lit && !still, markerEnd: { type: MarkerType.ArrowClosed, color: lit ? "#ffd18a" : "#7c57a0" }, style: lit ? { stroke: "#ffd18a", strokeWidth: 2 } : e.relation === "reference for" ? { strokeDasharray: "5 5" } : undefined };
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
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={FIT} minZoom={0.2} maxZoom={1.6} className="dark" nodesConnectable={false} deleteKeyCode={null}
            onNodeClick={(_, n) => setSelected(n.id)} onPaneClick={() => setSelected(null)}
            onSelectionChange={({ nodes: picked }) => picked[0] && picked[0].id !== selected && setSelected(picked[0].id)}>
            <Background color="#5a3d73" gap={26} size={1.2} />
            <Controls showInteractive={false} fitViewOptions={FIT} />
            <Refit count={nodes.length} />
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
