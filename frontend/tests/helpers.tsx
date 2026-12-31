import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import type { AnalysisSummary, FeatureDrift, QualityScore } from "@/lib/api";

export function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><ToastProvider>{ui}</ToastProvider></QueryClientProvider>);
}

/** Answer requests by path, and record them. */
export function serve(routes: Record<string, unknown | ((init?: RequestInit) => unknown)>, status = 200) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const path = url.replace("/api/v1", "");
    calls.push({ path, init });
    const key = Object.keys(routes).sort((a, b) => b.length - a.length).find((k) => path.startsWith(k));
    if (!key) return new Response(JSON.stringify({ error: { code: "not_found", message: `No route ${path}` } }), { status: 404 });
    const value = routes[key];
    return new Response(JSON.stringify(typeof value === "function" ? value(init) : value), { status });
  });
  return calls;
}

export const analysis = (changes: Partial<AnalysisSummary> = {}): AnalysisSummary => ({
  id: "a1", kind: "full", status: "completed", stage: null, attempts: 1,
  dataset: { dataset_id: "d1", dataset_name: "customers", version_id: "v2", number: 2, sha256: "ab".repeat(32) },
  reference: { dataset_id: "d1", dataset_name: "customers", version_id: "v1", number: 1, sha256: "cd".repeat(32) },
  contract: { id: "c1", name: "production", version_id: "cv1", number: 3 }, policy: { id: "p1", name: "Standard", version_id: "pv1", number: 1 },
  decision: "WARNING", quality_score: 91.24, decision_hash: "h", error_code: null, error_message: null, engine_version: "1.1.0",
  created_at: new Date().toISOString(), started_at: null, completed_at: new Date().toISOString(), ...changes,
});

const dimension = (name: string, score: number | null) => ({ name, score, weight: 0.2, effective_weight: score === null ? 0 : 0.25, contribution: (score ?? 0) * 0.25, formula: "f", details: [`About ${name}.`] });
export const scores: QualityScore = {
  overall: 91.24, coverage: 0.85, critical_violations: 1, warning: "1 critical contract violation exists regardless of this score.",
  dimensions: [dimension("completeness", 99), dimension("schema_compliance", 80), dimension("statistical_stability", null)],
};

export const feature = (changes: Partial<FeatureDrift> = {}): FeatureDrift => ({
  feature: "income", role: "feature", kind: "numeric", treated_as_discrete: false, classification: "significant_drift", severity: "high",
  reference_size: 6000, current_size: 5800, psi: 0.356, psi_noise_floor: 0.006, js_divergence: 0.062, wasserstein: 13898, wasserstein_normalized: 0.663,
  tests: [{ name: "Kolmogorov–Smirnov", statistic: 0.236, p_value: 1e-9, q_value: 1e-8, method: "asymptotic", degrees_of_freedom: null, applicable: true, limitation: "Assumes independent rows." }],
  summary: { reference_mean: 44311, current_mean: 58210, mean_difference: 13899, mean_difference_low: 13017, mean_difference_high: 14780 },
  infinite_values: 0, unseen_categories: [], unseen_fraction: 0, vanished_categories: [],
  missingness: { reference_fraction: 0, current_fraction: 0.114, difference: 0.114, difference_low: 0.1, difference_high: 0.12, p_value: 0, q_value: 0, classification: "potential_drift", reference_placeholders: 0, current_placeholders: 0 },
  distribution: { kind: "histogram", edges: [0, 1, 2, 3], labels: null, reference: [0.2, 0.5, 0.3], current: [0.1, 0.4, 0.5], clipped: true },
  reasons: ["PSI is 0.356, at or above the configured threshold of 0.25."], ...changes,
});
