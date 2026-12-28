"use client";

import { LineChart } from "lucide-react";
import { useEffect } from "react";
import { VersionPicker } from "@/components/features/analysis";
import { ProfileWorkspace } from "@/components/features/profile";
import { EmptyState, GlassPanel, Loaded, PageHeader } from "@/components/ui";
import { useDatasets, useProfile, useUrlState } from "@/lib/hooks";

export default function ProfilingPage() {
  const [params, setParams] = useUrlState();
  const datasets = useDatasets();
  const [dataset, version] = [params.get("dataset"), params.get("version")];
  const profile = useProfile(version);
  const first = datasets.data?.items[0];
  useEffect(() => {
    if (!dataset && first?.latest_version) setParams({ dataset: first.id, version: first.latest_version.id });
  }, [dataset, first, setParams]);
  return (
    <>
      <PageHeader title="Profiling" description="What each column contains, computed from every row. A profile describes data. It does not judge it."
        actions={<div className="w-full min-w-[min(420px,86vw)]"><VersionPicker label="Dataset" datasetId={dataset} versionId={version} onChange={(d, v) => setParams({ dataset: d, version: v, column: null })} /></div>} />
      {version ? <Loaded query={profile} rows={9}>{(p) => <ProfileWorkspace profile={p} selected={params.get("column")} onSelect={(column) => setParams({ column })} datasetId={dataset} versionId={version} name={datasets.data?.items.find((d) => d.id === dataset)?.name} />}</Loaded>
        : <GlassPanel><EmptyState icon={LineChart} title={first ? "Choose a dataset" : "Nothing to profile yet"}>Upload a dataset and its profile appears here by itself.</EmptyState></GlassPanel>}
    </>
  );
}
