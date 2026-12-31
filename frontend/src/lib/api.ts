import type { components } from "./schema";

type S = components["schemas"];

export type Me = S["MeOut"];
export type Role = S["Role"];
export type Dataset = S["DatasetOut"];
export type Version = S["VersionOut"];
export type VersionSummary = S["VersionSummary"];
export type Upload = S["UploadOut"];
export type Preview = S["PreviewOut"];
export type Profile = S["DatasetProfile"];
export type ColumnProfile = S["ColumnProfile"];
export type Contract = S["ContractOut"];
export type ContractVersion = S["ContractVersionOut"];
export type Rule = S["Contract"]["rules"][number];
export type Policy = S["PolicyOut"];
export type PolicyVersion = S["PolicyVersionOut"];
export type GatePolicy = S["GatePolicy"];
export type AnalysisSummary = S["AnalysisSummary"];
export type Analysis = S["AnalysisOut"];
export type AnalysisResult = S["AnalysisResult"];
export type AnalysisKind = S["AnalysisKind"];
export type AnalysisRequest = S["AnalysisIn"];
export type DriftResult = S["DriftResult"];
export type FeatureDrift = S["FeatureDrift"];
export type DriftClass = S["DriftClass"];
export type DriftConfig = S["DriftConfig"];
export type Anomalies = S["AnomalyResult"];
export type LabelCheck = S["LabelCheck"];
export type RuleResult = S["RuleResult"];
export type Finding = S["Finding"];
export type Explanation = S["Explanation"];
export type QualityScore = S["QualityScore"];
export type Severity = S["Severity"];
export type Lineage = S["LineageOut"];
export type LineageNode = S["LineageNode"];
export type Overview = S["OverviewOut"];
export type Notifications = S["NotificationsOut"];
export type SearchHit = S["SearchHit"];
export type ApiKey = S["ApiKeyOut"];
export type ApiKeyCreated = S["ApiKeyCreated"];
export type User = S["UserOut"];
export type AuditEvent = S["AuditOut"];
export type History = S["HistoryOut"];
export type Relationships = S["Relationships"];
export type RelationshipChange = S["RelationshipChange"];
export type CleaningPlan = S["CleaningPlan"];
export type ErasurePreview = S["ErasurePreview"];
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Sent with every request; the API refuses cookie writes without it. */
const CLIENT = { "X-DataSentinel-Client": "web" };

function toError(status: number, body: unknown): ApiError {
  const error = (body as { error?: { code?: string; message?: string; request_id?: string } } | null)?.error;
  if (error?.message) return new ApiError(status, error.code ?? "error", error.message, error.request_id);
  return new ApiError(
    status,
    "unavailable",
    status >= 500 ? "The DataSentinel server is not responding. Check that it is running." : `Request failed (${status}).`,
  );
}

export async function api<T = void>(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: init.method ?? "GET",
      headers: init.body === undefined ? CLIENT : { ...CLIENT, "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      signal: init.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "offline", "The server cannot be reached. Check your connection.");
  }
  const text = await response.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    // Not JSON: a proxy or gateway answered instead of the API.
  }
  if (!response.ok) throw toError(response.status, body);
  return body as T;
}

/** Upload with progress, which fetch does not offer. */
export function upload(path: string, form: FormData, onProgress: (share: number) => void, signal?: AbortSignal): Promise<Upload> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/v1${path}`);
    for (const [name, value] of Object.entries(CLIENT)) request.setRequestHeader(name, value);
    request.upload.onprogress = (event) => event.lengthComputable && onProgress(event.loaded / event.total);
    request.onerror = () => reject(new ApiError(0, "offline", "The upload was interrupted. Nothing was stored."));
    request.onabort = () => reject(new ApiError(0, "aborted", "The upload was cancelled. Nothing was stored."));
    request.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(request.responseText);
      } catch {
        // Handled by toError below.
      }
      if (request.status >= 200 && request.status < 300 && body) resolve(body as Upload);
      else reject(toError(request.status, body));
    };
    signal?.addEventListener("abort", () => request.abort());
    request.send(form);
  });
}

export function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  const text = search.toString();
  return text ? `?${text}` : "";
}
