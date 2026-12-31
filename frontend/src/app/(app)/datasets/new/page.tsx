"use client";

import { CheckCircle2, FileSpreadsheet, UploadCloud, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useRef, useState } from "react";
import { cx, DataTable, Field, GlassPanel, InlineError, PageHeader, SeverityBadge } from "@/components/ui";
import { api, upload, type Dataset, type Upload } from "@/lib/api";
import { bytes, integer, percent, plural, sentence, shortHash } from "@/lib/format";
import { useAction, useContracts, useDatasets, usePolicies, useStartAnalysis, useUrlState, useVersions } from "@/lib/hooks";
import { parsePreview, type FilePreview } from "@/lib/preview";

type Limits = { max_upload_mb: number; max_rows: number; max_columns: number };

function DropZone({ file, preview, onFile, limits, disabled }: { file: File | null; preview: FilePreview | null; onFile: (file: File | null) => void; limits?: Limits; disabled: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const [over, setOver] = useState(false);
  return (
    <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled && e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]); }}
      className={cx("glass relative overflow-hidden transition-shadow duration-300", over && "shadow-[0_24px_70px_-20px_rgb(255_194_75/0.55)]")}>
      <div aria-hidden className={cx("absolute inset-0 bg-[url(/scene/landscape.webp)] bg-[72%_42%] bg-cover transition duration-700", over ? "scale-105 opacity-95" : "opacity-60")} />
      <div aria-hidden className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,rgb(18_11_27/0.82),rgb(18_11_27/0.52)_75%)]" />
      <input ref={input} id={id} type="file" accept=".csv,.parquet" className="sr-only" disabled={disabled} onChange={(e) => { onFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      <div className="relative flex min-h-[290px] flex-col items-center justify-center px-6 py-10 text-center">
        <div className={cx("mb-5 grid h-[92px] w-[92px] place-items-center rounded-full border-2 bg-midnight/70 transition duration-300", over ? "scale-110 border-gold text-gold" : "border-holo/60 text-holo")}>
          {file ? <FileSpreadsheet size={38} strokeWidth={1.4} /> : <UploadCloud size={40} strokeWidth={1.4} />}
        </div>
        {file ? (
          <>
            <p className="max-w-full truncate text-[19px] font-semibold">{file.name}</p>
            <p className="mt-1 text-soft">{bytes(file.size)}{preview?.kind === "csv" && `, ${preview.columns.length} columns`}</p>
            <button type="button" className="btn btn-ghost btn-sm mt-4" disabled={disabled} onClick={() => onFile(null)}><X size={15} /> Choose another file</button>
          </>
        ) : (
          <>
            <p className="font-serif text-[25px] font-semibold">{over ? "Let go to add the file" : "Drop a file into the portal"}</p>
            <p className="mt-1.5 text-[#e2d5ea]">CSV or Parquet{limits && `, up to ${integer(limits.max_upload_mb)} MB and ${integer(limits.max_rows)} rows`}</p>
            <label htmlFor={id} className="btn btn-primary mt-5 cursor-pointer has-focus:outline-2" tabIndex={-1}>Browse files</label>
            <button type="button" className="sr-only focus:not-sr-only focus:mt-3" onClick={() => input.current?.click()}>Browse files with the keyboard</button>
          </>
        )}
      </div>
    </div>
  );
}

function Uploaded({ result }: { result: Upload }) {
  const router = useRouter();
  const contracts = useContracts();
  const policies = usePolicies();
  const versions = useVersions(result.dataset.id);
  const { version, dataset } = result;
  const [target, setTarget] = useState(dataset.target_column ?? "");
  const [contract, setContract] = useState(dataset.contract_id ?? "");
  const [policy, setPolicy] = useState(dataset.policy_id ?? "");
  const [baseline, setBaseline] = useState(dataset.baseline_version_id ?? "");
  const start = useStartAnalysis((a) => router.push(`/reports/${a.id}`));
  const save = useAction(() => api<Dataset>(`/datasets/${dataset.id}`, { method: "PATCH", body: { target_column: target || null, contract_id: contract || null, policy_id: policy || null, baseline_version_id: baseline || null } }));
  const issues = version.ingest.issues;
  const error = save.error ?? start.error;
  return (
    <div className="space-y-5">
      <GlassPanel>
        <div className="flex flex-wrap items-center gap-4">
          <CheckCircle2 size={40} strokeWidth={1.4} className="text-good" />
          <div className="min-w-0 flex-1">
            <h2 className="font-serif text-[23px] font-semibold">{result.deduplicated ? `This file is already stored as v${version.number}` : `${dataset.name} v${version.number} is stored`}</h2>
            <p className="text-soft">{plural(version.row_count, "row")}, {plural(version.column_count, "column")}, content hash <code className="font-mono text-[13.5px]" title={version.sha256}>{shortHash(version.sha256)}</code>. {result.deduplicated ? "Nothing was added." : "Profiling has started."}</p>
          </div>
          <Link href={`/datasets/${dataset.id}`} className="btn btn-ghost">Open the dataset</Link>
        </div>
      </GlassPanel>
      {issues.length > 0 && (
        <GlassPanel title="Noticed while reading the file">
          <ul className="space-y-2.5">{issues.map((i) => <li key={`${i.code}${i.column}`} className="flex items-start gap-3"><SeverityBadge severity={i.severity} /><span>{i.message}</span></li>)}</ul>
          {version.ingest.malformed_examples.length > 0 && <p className="mt-3 text-[14px] text-soft">First affected lines: {version.ingest.malformed_examples.slice(0, 8).map((e) => `${e.line} (${e.found} of ${e.expected} fields)`).join(", ")}.</p>}
        </GlassPanel>
      )}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <GlassPanel title="Detected columns">
          <DataTable caption="Detected columns" rows={version.ingest.columns} rowKey={(c) => c.name} maxHeight={380} columns={[
            { key: "n", header: "Column", cell: (c) => <span className="font-medium">{c.name}</span> },
            { key: "t", header: "Type", cell: (c) => <span className="text-soft">{sentence(c.logical_type)}</span> },
            { key: "g", header: "Gaps", cell: (c) => <span className="text-soft">{c.nullable ? "Has missing values" : "Complete"}</span> },
            { key: "i", header: "Unreadable", align: "right", cell: (c) => integer(c.invalid_count) },
          ]} />
        </GlassPanel>
        <GlassPanel title="Release settings" hint="Used whenever this dataset is analysed without other instructions, including from the SDK and CI.">
          <form className="space-y-4" onSubmit={async (e) => {
            e.preventDefault();
            await save.mutateAsync(undefined);
            start.mutate({ kind: "full", dataset_version_id: version.id });
          }}>
            <Field label="Label column" help="Its drift is reported as label shift.">{(p) => <select {...p} className="field" value={target} onChange={(e) => setTarget(e.target.value)}><option value="">No label</option>{version.ingest.columns.map((c) => <option key={c.name}>{c.name}</option>)}</select>}</Field>
            <Field label="Baseline version" help="New versions are compared with this one.">{(p) => <select {...p} className="field" value={baseline} onChange={(e) => setBaseline(e.target.value)}><option value="">No baseline</option>{versions.data?.items.map((v) => <option key={v.id} value={v.id}>v{v.number}</option>)}</select>}</Field>
            <Field label="Contract" help="You can draft one from the profile on the dataset page.">{(p) => <select {...p} className="field" value={contract} onChange={(e) => setContract(e.target.value)}><option value="">No contract</option>{contracts.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}</Field>
            <Field label="Policy">{(p) => <select {...p} className="field" value={policy} onChange={(e) => setPolicy(e.target.value)}><option value="">Workspace default</option>{policies.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}</Field>
            {error && <InlineError message={error.message} />}
            <div className="flex justify-end"><button className="btn btn-primary" disabled={save.isPending || start.isPending}>Save and analyze</button></div>
          </form>
        </GlassPanel>
      </div>
    </div>
  );
}

export default function UploadPage() {
  const client = useQueryClient();
  const [params] = useUrlState();
  const limits = useQuery({ queryKey: ["limits"], queryFn: () => api<Limits>("/limits"), staleTime: Infinity });
  const datasets = useDatasets();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<FilePreview | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [existing, setExisting] = useState(params.get("dataset") ?? "");
  const [name, setName] = useState("");
  const [result, setResult] = useState<Upload | null>(null);
  const abort = useRef<AbortController | null>(null);

  async function choose(next: File | null) {
    setProblem(null);
    setPreview(null);
    setFile(null);
    if (!next) return;
    if (limits.data && next.size > limits.data.max_upload_mb * 1024 ** 2) return setProblem(`${next.name} is ${bytes(next.size)}. The limit is ${integer(limits.data.max_upload_mb)} MB.`);
    const checked = await parsePreview(next);
    if ("problem" in checked) return setProblem(checked.problem);
    setFile(next);
    setPreview(checked);
    if (!name) setName(next.name.replace(/\.[^.]+$/, ""));
  }

  async function send(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    const fields = new FormData(event.currentTarget);
    const form = new FormData();
    for (const key of ["name", "description", "project", "source", "note", "encoding", "delimiter"]) {
      const value = fields.get(key);
      if (typeof value === "string" && value) form.set(key, value);
    }
    for (const column of String(fields.get("text_columns") ?? "").split(",")) if (column.trim()) form.append("text_columns", column.trim());
    form.set("file", file);
    abort.current = new AbortController();
    setProblem(null);
    setProgress(0);
    try {
      setResult(await upload(existing ? `/datasets/${existing}/versions` : "/datasets", form, setProgress, abort.current.signal));
      void client.invalidateQueries();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setProgress(null);
    }
  }

  if (result) return (<><PageHeader title="Upload complete" back={{ href: "/datasets", label: "All datasets" }} /><Uploaded result={result} /></>);
  const busy = progress !== null;
  return (
    <>
      <PageHeader title="Upload a dataset" description="The file is checked, hashed and profiled on your own server. It is never executed and never sent to another service." back={{ href: "/datasets", label: "All datasets" }} />
      <form onSubmit={send} className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.45fr)_minmax(340px,1fr)]">
        <div className="min-w-0 space-y-5">
          <DropZone file={file} preview={preview} onFile={(f) => void choose(f)} limits={limits.data} disabled={busy} />
          {problem && <InlineError message={problem} />}
          {busy && (
            <GlassPanel>
              <div className="mb-2 flex items-center justify-between gap-4"><span role="status">{progress < 1 ? "Uploading" : "Checking rows and inferring types"}</span><span className="tabular text-soft">{percent(progress, 0)}</span></div>
              <div role="progressbar" aria-label="Upload" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded-full bg-[#3b2650]"><div className="h-full rounded-full bg-gradient-to-r from-violet via-magenta to-gold transition-[width]" style={{ width: percent(progress) }} /></div>
              <button type="button" className="btn btn-ghost btn-sm mt-3" onClick={() => abort.current?.abort()}>Cancel upload</button>
            </GlassPanel>
          )}
          {preview?.kind === "csv" && (
            <GlassPanel title="Preview" hint="The first rows, read in your browser before anything is uploaded.">
              <div className="overflow-auto" tabIndex={0} role="region" aria-label="File preview">
                <table className="text-left text-[14px]"><thead><tr>{preview.columns.map((c, i) => <th key={i} scope="col" className="whitespace-nowrap px-3 pb-2 font-semibold text-soft">{c || "(no name)"}</th>)}</tr></thead>
                  <tbody>{preview.rows.map((row, i) => <tr key={i} className="border-t border-holo/12">{preview.columns.map((_, j) => <td key={j} className="max-w-[220px] truncate whitespace-nowrap px-3 py-1.5">{row[j] || <span className="text-muted">empty</span>}</td>)}</tr>)}</tbody></table>
              </div>
            </GlassPanel>
          )}
          {preview?.kind === "parquet" && <p className="px-1 text-soft">Parquet files carry their own schema. Columns are shown after the upload.</p>}
        </div>
        <GlassPanel title="About this data" className="self-start">
          <div className="space-y-4">
            <Field label="Add to">{(p) => <select {...p} className="field" value={existing} onChange={(e) => setExisting(e.target.value)}><option value="">A new dataset</option>{datasets.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name}, as v{(d.latest_version?.number ?? 0) + 1}</option>)}</select>}</Field>
            {!existing && (
              <>
                <Field label="Name">{(p) => <input {...p} name="name" className="field" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />}</Field>
                <Field label="Description">{(p) => <textarea {...p} name="description" className="field" rows={2} maxLength={2000} />}</Field>
                <Field label="Project">{(p) => <input {...p} name="project" className="field" defaultValue="default" maxLength={80} />}</Field>
              </>
            )}
            <Field label="Source" help="Where the file came from. Shown in the lineage.">{(p) => <input {...p} name="source" className="field" placeholder="warehouse.customers" maxLength={300} />}</Field>
            <Field label="What changed">{(p) => <input {...p} name="note" className="field" maxLength={300} />}</Field>
            {preview?.kind === "csv" && (
              <div className="grid grid-cols-2 gap-3">
                <Field label="Encoding">{(p) => <select {...p} name="encoding" className="field" defaultValue="utf-8"><option value="utf-8">UTF-8</option><option value="latin-1">Latin-1</option><option value="cp1252">Windows-1252</option><option value="utf-16">UTF-16</option></select>}</Field>
                <Field label="Delimiter">{(p) => <select {...p} name="delimiter" className="field" defaultValue=""><option value="">Detect</option><option value=",">Comma</option><option value=";">Semicolon</option><option value="tab">Tab</option><option value="|">Pipe</option></select>}</Field>
                <div className="col-span-2"><Field label="Keep as text" help="Columns to read exactly as written, separated by commas. For labels such as None, 007 or 1.0.">{(p) => <input {...p} name="text_columns" className="field" autoComplete="off" />}</Field></div>
              </div>
            )}
            <button className="btn btn-primary w-full" disabled={!file || busy}><UploadCloud size={17} /> {busy ? "Uploading" : "Upload and profile"}</button>
          </div>
        </GlassPanel>
      </form>
    </>
  );
}
