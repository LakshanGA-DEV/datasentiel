"use client";

import { Radar } from "lucide-react";
import { AnomalyWorkspace } from "@/components/features/anomalies";
import { AnalysisPage } from "@/components/features/pick-analysis";
import { EmptyState, GlassPanel } from "@/components/ui";

export default function AnomaliesPage() {
  return (
    <AnalysisPage title="Anomaly explorer" kind="anomalies" kinds={["anomalies", "full"]} icon={Radar}
      description="Rows whose values are unusual for this dataset, found by four methods with different assumptions."
      empty="Run anomaly detection on a dataset to see which rows stand out and why.">
      {(a) => a.result?.anomalies ? <AnomalyWorkspace key={a.id} anomalies={a.result.anomalies} /> : <GlassPanel><EmptyState title="This analysis did not look for anomalies" /></GlassPanel>}
    </AnalysisPage>
  );
}
