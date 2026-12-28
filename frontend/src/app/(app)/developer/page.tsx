"use client";

import { ExternalLink } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useUrlState } from "@/lib/hooks";
import { CodeBlock } from "@/components/ui/code";
import { DataTable, GlassPanel, Loaded, PageHeader, SearchInput, TabPanel, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { cli, EXIT_CODES, python, workflow } from "@/lib/snippets";
import { KeyManager } from "./keys";

type OpenApi = { paths: Record<string, Record<string, { summary?: string; description?: string; tags?: string[] }>> };
const METHOD: Record<string, string> = { get: "text-holo", post: "text-good", patch: "text-gold", delete: "text-bad" };

function Reference() {
  const [search, setSearch] = useState("");
  // Read from the running server, so this list cannot fall behind the code.
  const spec = useQuery({ queryKey: ["openapi"], queryFn: () => api<OpenApi>("/openapi.json"), staleTime: Infinity });
  return (
    <GlassPanel title="REST API" actions={<a href="/api/v1/docs" target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm">Interactive reference <ExternalLink size={14} /></a>}>
      <p className="mb-4 max-w-[80ch] text-soft">Send <code className="font-mono text-[14px] text-gold">Authorization: Bearer &lt;key&gt;</code>. Lists take <code className="font-mono text-[14px]">limit</code> and <code className="font-mono text-[14px]">offset</code>. Every error has a code, a message and a request id.</p>
      <SearchInput label="Find an endpoint" value={search} onChange={setSearch} className="mb-4 max-w-sm" />
      <Loaded query={spec}>{(s) => {
        const rows = Object.entries(s.paths).flatMap(([path, methods]) => Object.entries(methods).map(([method, o]) => ({ path, method, tag: o.tags?.[0] ?? "", text: o.description?.split("\n")[0]?.replaceAll("``", "") || o.summary || "" }))).filter((r) => `${r.path} ${r.text} ${r.tag}`.toLowerCase().includes(search.toLowerCase()));
        return <DataTable caption="Endpoints" maxHeight={620} rows={rows} rowKey={(r) => r.method + r.path} empty={<p className="text-soft">No endpoint matches.</p>} columns={[
          { key: "m", header: "Method", cell: (r) => <span className={`font-mono text-[13.5px] font-bold uppercase ${METHOD[r.method] ?? ""}`}>{r.method}</span> },
          { key: "p", header: "Path", cell: (r) => <code className="font-mono text-[13.5px]">{r.path}</code> },
          { key: "d", header: "Purpose", className: "min-w-[260px]", cell: (r) => <span className="text-soft">{r.text}</span> },
        ]} />;
      }}</Loaded>
    </GlassPanel>
  );
}

export default function DeveloperPage() {
  const [params, setParams] = useUrlState();
  const tab = params.get("tab") ?? "python";
  const origin = typeof window === "undefined" ? "http://localhost:3000" : window.location.origin;
  return (
    <>
      <PageHeader title="Developer toolkit" description="Run the same checks from Python, a terminal or CI. Every example uses commands that exist in this version." />
      <Tabs label="Toolkit" value={tab} onChange={(value) => setParams({ tab: value })} tabs={[{ value: "python", label: "Python SDK" }, { value: "cli", label: "CLI" }, { value: "actions", label: "GitHub Actions" }, { value: "api", label: "REST API" }, { value: "keys", label: "API keys" }]}>
        <TabPanel value="python"><div className="grid grid-cols-1 gap-5 xl:grid-cols-2">{python(origin).map((s) => <CodeBlock key={s.title} {...s} />)}</div></TabPanel>
        <TabPanel value="cli">
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <div className="space-y-5">{cli(origin).map((s) => <CodeBlock key={s.title} {...s} />)}</div>
            <GlassPanel title="Exit codes" className="self-start"><DataTable caption="Exit codes" rows={EXIT_CODES} rowKey={(e) => String(e.code)} columns={[{ key: "c", header: "Code", align: "right", cell: (e) => <span className="font-mono font-bold text-gold">{e.code}</span> }, { key: "m", header: "Meaning", cell: (e) => e.meaning }]} /></GlassPanel>
          </div>
        </TabPanel>
        <TabPanel value="actions">
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <CodeBlock title=".github/workflows/dataset-gate.yml" code={workflow} />
            <GlassPanel title="Set it up" className="self-start">
              <ol className="list-decimal space-y-3 pl-5 text-soft marker:font-semibold marker:text-gold">
                <li>Create an API key with the editor role under API keys.</li>
                <li>Store it as the repository secret <code className="font-mono text-[14px] text-ink">DATASENTINEL_API_KEY</code>. Never write it into the workflow.</li>
                <li>Store the server address as the secret <code className="font-mono text-[14px] text-ink">DATASENTINEL_URL</code>. GitHub has to be able to reach it.</li>
                <li>Set a contract and a baseline version in the release settings of the dataset.</li>
                <li>Commit the workflow. A BLOCK fails the job. A WARNING passes unless you set <code className="font-mono text-[14px] text-ink">fail-on-warning</code>.</li>
              </ol>
            </GlassPanel>
          </div>
        </TabPanel>
        <TabPanel value="api"><Reference /></TabPanel>
        <TabPanel value="keys"><KeyManager /></TabPanel>
      </Tabs>
    </>
  );
}
