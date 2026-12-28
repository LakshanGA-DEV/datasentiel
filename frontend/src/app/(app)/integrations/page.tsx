"use client";

import { Braces, GitPullRequest, Plug, SquareTerminal, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { GlassPanel, Loaded, PageHeader, StatusIndicator } from "@/components/ui";
import { api, type ApiKey } from "@/lib/api";
import { ago } from "@/lib/format";
import { useKeys } from "../developer/keys";

const ITEMS: { icon: LucideIcon; name: string; text: string }[] = [
  { icon: Braces, name: "Python SDK", text: "Upload, analyze and gate from notebooks and pipelines. Typed and installable from the repository." },
  { icon: SquareTerminal, name: "Command line", text: "Every workflow in the terminal, with exit codes made for scripts." },
  { icon: GitPullRequest, name: "GitHub Actions", text: "A reusable action that fails a pull request when its data is blocked." },
  { icon: Plug, name: "REST API", text: "Versioned, documented with OpenAPI, with one error format." },
];

const live = (keys: ApiKey[]) => keys.filter((k) => !k.revoked_at && (!k.expires_at || new Date(k.expires_at) > new Date()));

export default function IntegrationsPage() {
  const keys = useKeys();
  const ready = useQuery({ queryKey: ["ready"], queryFn: () => api("/limits").then(() => "ok"), refetchInterval: 30_000 });
  return (
    <>
      <PageHeader title="Integrations" description="Ways to run DataSentinel outside this window. All of them use the same API and leave the same records." actions={<Link href="/developer" className="btn btn-primary">Open the developer toolkit</Link>} />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <GlassPanel title="Available">
          <ul className="divide-y divide-holo/12">{ITEMS.map(({ icon: Icon, name, text }) => <li key={name} className="flex items-start gap-4 py-4 first:pt-1"><Icon aria-hidden size={27} strokeWidth={1.5} className="mt-0.5 shrink-0 text-holo" /><div><h3 className="font-semibold">{name}</h3><p className="text-soft">{text}</p></div></li>)}</ul>
        </GlassPanel>
        <div className="space-y-5">
          <GlassPanel title="Connection status">
            <p className="mb-4 flex items-center justify-between gap-3">API <StatusIndicator status={ready.data === "ok" ? "healthy" : ready.isLoading ? "queued" : "failed"} label={ready.data === "ok" ? "Reachable" : ready.isLoading ? "Checking" : "Not reachable"} /></p>
            <Loaded query={keys} rows={2}>{(items) => {
              const active = live(items);
              const used = active.filter((k) => k.last_used_at).sort((a, b) => b.last_used_at!.localeCompare(a.last_used_at!));
              return active.length ? (
                <ul className="space-y-3 border-t border-holo/15 pt-4">{[...used, ...active.filter((k) => !k.last_used_at)].map((k) => <li key={k.id} className="flex items-center justify-between gap-3"><span className="min-w-0 truncate">{k.name}</span><span className="whitespace-nowrap text-[14px] text-soft">{k.last_used_at ? `Used ${ago(k.last_used_at)}` : "Never used"}</span></li>)}</ul>
              ) : <p className="border-t border-holo/15 pt-4 text-soft">No client has a key yet. <Link href="/developer?tab=keys" className="text-gold underline">Create one</Link> to connect the SDK, the CLI or CI.</p>;
            }}</Loaded>
          </GlassPanel>
          <GlassPanel title="Not available yet"><p className="text-soft">Warehouse connectors, object stores and alerts by e-mail or Slack are planned. They are not part of this version.</p></GlassPanel>
        </div>
      </div>
    </>
  );
}
