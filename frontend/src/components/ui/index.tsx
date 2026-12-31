"use client";

import {
  AlertTriangle, Ban, CheckCircle2, CircleDashed, CircleSlash, Clock3, Inbox, Info, Loader2, RotateCcw, Search, ShieldAlert, X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { Dialog as RDialog, Tabs as RTabs, Tooltip as RTooltip } from "radix-ui";
import { createContext, useCallback, useContext, useId, useMemo, useState, type ComponentProps, type ReactNode } from "react";
import type { ApiError, Severity } from "@/lib/api";
import { cx } from "@/lib/cx";
import { integer } from "@/lib/format";

export { cx };

/* ------------------------------------------------------------- surfaces */

export function GlassPanel({ title, hint, actions, children, className, bodyClassName, ...rest }: {
  title?: ReactNode;
  hint?: string;
  actions?: ReactNode;
  bodyClassName?: string;
} & Omit<ComponentProps<"section">, "title">) {
  const id = useId();
  return (
    <section aria-labelledby={title ? id : undefined} className={cx("glass glass-blur min-w-0", className)} {...rest}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 pt-4">
          {title && (
            <h2 id={id} className="flex items-center gap-2 font-serif text-[19px] font-semibold">
              {title}
              {hint && <Hint text={hint} />}
            </h2>
          )}
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cx("p-5", title ? "pt-3.5" : "", bodyClassName)}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, description, actions, back }: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  back?: { href: string; label: string };
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4 pb-6 pt-7 md:pt-10">
      <div className="min-w-0 max-w-3xl">
        {back && (
          <Link href={back.href} className="mb-2 inline-block text-sm text-soft underline decoration-holo/50 hover:text-ink">
            {back.label}
          </Link>
        )}
        <h1 className="break-words font-serif text-[32px] font-semibold leading-tight md:text-[38px]">{title}</h1>
        {description && <p className="mt-2 max-w-[68ch] text-[15.5px] text-soft">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </div>
  );
}

/* --------------------------------------------------------------- status */

const STATUS: Record<string, { label: string; icon: LucideIcon; tone: string }> = {
  PASS: { label: "Pass", icon: CheckCircle2, tone: "border-good/45 bg-[#0f3a2a]/80 text-[#a9f0cb]" },
  WARNING: { label: "Warning", icon: AlertTriangle, tone: "border-warn/50 bg-[#4a2f0a]/80 text-[#ffdc97]" },
  BLOCK: { label: "Block", icon: Ban, tone: "border-bad/50 bg-[#4d1124]/80 text-[#ffc0c6]" },
  healthy: { label: "Healthy", icon: CheckCircle2, tone: "border-good/45 bg-[#0f3a2a]/80 text-[#a9f0cb]" },
  attention: { label: "Needs attention", icon: AlertTriangle, tone: "border-warn/50 bg-[#4a2f0a]/80 text-[#ffdc97]" },
  blocked: { label: "Blocked", icon: Ban, tone: "border-bad/50 bg-[#4d1124]/80 text-[#ffc0c6]" },
  not_evaluated: { label: "Not evaluated", icon: CircleDashed, tone: "border-soft/30 bg-plum/70 text-soft" },
  queued: { label: "Queued", icon: Clock3, tone: "border-holo/40 bg-violet-deep/80 text-[#e3ccff]" },
  running: { label: "Running", icon: Loader2, tone: "border-holo/60 bg-violet-deep/80 text-[#e3ccff]" },
  completed: { label: "Completed", icon: CheckCircle2, tone: "border-good/45 bg-[#0f3a2a]/80 text-[#a9f0cb]" },
  failed: { label: "Failed", icon: ShieldAlert, tone: "border-bad/50 bg-[#4d1124]/80 text-[#ffc0c6]" },
  cancelled: { label: "Cancelled", icon: CircleSlash, tone: "border-soft/30 bg-plum/70 text-soft" },
  no_significant_drift: { label: "No significant drift", icon: CheckCircle2, tone: "border-good/45 bg-[#0f3a2a]/80 text-[#a9f0cb]" },
  potential_drift: { label: "Potential drift", icon: AlertTriangle, tone: "border-warn/50 bg-[#4a2f0a]/80 text-[#ffdc97]" },
  significant_drift: { label: "Significant drift", icon: ShieldAlert, tone: "border-coral/60 bg-[#55201c]/80 text-[#ffc9bf]" },
  insufficient_evidence: { label: "Insufficient evidence", icon: CircleDashed, tone: "border-soft/30 bg-plum/70 text-soft" },
};

/** State as icon plus words. Colour only supports it. */
export function StatusIndicator({ status, label, className }: { status: string; label?: string; className?: string }) {
  const s = STATUS[status] ?? { label: status, icon: Info, tone: "border-soft/30 bg-plum/70 text-soft" };
  const Icon = s.icon;
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[13px] font-semibold", s.tone, className)}>
      <Icon aria-hidden size={13} strokeWidth={2.4} className={status === "running" ? "animate-spin" : undefined} />
      {label ?? s.label}
    </span>
  );
}

const SEVERITY: Record<Severity, string> = {
  critical: "border-bad/60 bg-[#5a1026]/80 text-[#ffd0d4]",
  high: "border-coral/55 bg-[#55201c]/70 text-[#ffc9bf]",
  medium: "border-warn/45 bg-[#4a2f0a]/70 text-[#ffdc97]",
  low: "border-holo/40 bg-violet-deep/80 text-[#e3ccff]",
  informational: "border-soft/30 bg-plum/70 text-soft",
};

export const SeverityBadge = ({ severity }: { severity: Severity }) => (
  <span className={cx("inline-block whitespace-nowrap rounded-md border px-2 py-px text-[12.5px] font-semibold capitalize", SEVERITY[severity])}>{severity}</span>
);

/* -------------------------------------------------------------- metrics */

export function MetricCard({ icon: Icon, label, value, note, tone = "violet", href }: {
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  note?: ReactNode;
  tone?: "violet" | "gold" | "good" | "bad";
  href?: string;
}) {
  const colour = { violet: "text-holo", gold: "text-gold", good: "text-good", bad: "text-bad" }[tone];
  const body = (
    <>
      <Icon aria-hidden size={34} strokeWidth={1.5} className={cx("shrink-0", colour)} />
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
          <span className="tabular text-[25px] font-semibold leading-none">{value}</span>
          {note && <span className="tabular whitespace-nowrap rounded-full bg-midnight/60 px-2 py-0.5 text-[12.5px] font-medium text-gold">{note}</span>}
        </span>
        <span className="mt-1 block text-[13.5px] text-soft">{label}</span>
      </span>
    </>
  );
  const look = "glass glass-blur flex items-center gap-3.5 px-4 py-3.5";
  return href ? (
    <Link href={href} className={cx(look, "transition duration-200 hover:-translate-y-0.5 hover:shadow-lift")}>
      {body}
    </Link>
  ) : (
    <div className={look}>{body}</div>
  );
}

/** Label and value pairs. */
export function Facts({ items, columns = "grid-cols-2 sm:grid-cols-3" }: { items: [ReactNode, ReactNode][]; columns?: string }) {
  return (
    <dl className={cx("grid gap-x-6 gap-y-3.5", columns)}>
      {items.map(([label, value], i) => (
        <div key={i} className="min-w-0">
          <dt className="text-[13px] text-muted">{label}</dt>
          <dd className="tabular mt-0.5 break-words font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ---------------------------------------------------------------- table */

export type Column<T> = {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  align?: "right";
  className?: string;
  /** Provide a value to make the column sortable. */
  sort?: (row: T) => number | string | null;
};

export function DataTable<T>({ caption, columns, rows, rowKey, onRowClick, selectedKey, empty, maxHeight }: {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  selectedKey?: string | null;
  empty?: ReactNode;
  maxHeight?: number;
}) {
  const [order, setOrder] = useState<{ key: string; down: boolean } | null>(null);
  const sorted = useMemo(() => {
    const by = columns.find((c) => c.key === order?.key)?.sort;
    if (!by || !order) return rows;
    return [...rows].sort((a, b) => {
      const [x, y] = [by(a), by(b)];
      if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1; // Missing values last.
      const result = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return order.down ? -result : result;
    });
  }, [rows, columns, order]);
  if (!rows.length) return <>{empty ?? <EmptyState title="Nothing here yet" />}</>;
  return (
    <div className="relative -mx-1 overflow-auto px-1" style={{ maxHeight }} tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full border-collapse text-left text-[14.5px]">
        <caption className="sr-only">{caption}</caption>
        <thead className={maxHeight ? "sticky top-0 z-10 bg-aubergine" : undefined}>
          <tr className="text-[13.5px] text-soft">
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                aria-sort={order?.key === c.key ? (order.down ? "descending" : "ascending") : undefined}
                className={cx("whitespace-nowrap px-2.5 pb-2.5 pt-1 font-medium", c.align === "right" && "text-right", c.className)}
              >
                {c.sort ? (
                  <button type="button" className="hover:text-ink" onClick={() => setOrder((o) => (o?.key !== c.key ? { key: c.key, down: true } : o.down ? { key: c.key, down: false } : null))}>
                    {c.header}
                    <span aria-hidden className="ml-1 inline-block w-2 text-gold">{order?.key === c.key ? (order.down ? "↓" : "↑") : ""}</span>
                  </button>
                ) : (
                  c.header
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => {
            const key = rowKey(row);
            return (
              <tr
                key={key}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                aria-selected={selectedKey === key || undefined}
                className={cx("border-t border-holo/12 transition-colors", onRowClick && "cursor-pointer hover:bg-violet/10", selectedKey === key && "bg-violet/18")}
              >
                {columns.map((c) => (
                  <td key={c.key} className={cx("px-2.5 py-2.5 align-middle", c.align === "right" && "text-right", c.className)}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  if (total <= limit) return null;
  return (
    <nav aria-label="Pages" className="mt-4 flex items-center justify-between gap-3 text-sm text-soft">
      <span className="tabular">
        {integer(offset + 1)}–{integer(Math.min(total, offset + limit))} of {integer(total)}
      </span>
      <span className="flex gap-2">
        <button className="btn btn-ghost btn-sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</button>
        <button className="btn btn-ghost btn-sm" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</button>
      </span>
    </nav>
  );
}

/* --------------------------------------------------------------- inputs */

export function Field({ label, help, error, children, className }: {
  label: string;
  help?: ReactNode;
  error?: string | null;
  className?: string;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode;
}) {
  const id = useId();
  const note = error ?? help;
  return (
    <div className={className}>
      <label htmlFor={id} className="label">{label}</label>
      {children({ id, "aria-describedby": note ? `${id}-note` : undefined, "aria-invalid": error ? true : undefined })}
      {note && <p id={`${id}-note`} className={cx("mt-1.5 text-[13px]", error ? "text-[#ffb3ba]" : "text-muted")}>{note}</p>}
    </div>
  );
}

export function SearchInput({ value, onChange, label, className }: { value: string; onChange: (value: string) => void; label: string; className?: string }) {
  return (
    <div className={cx("relative", className)}>
      <Search aria-hidden size={17} className="absolute left-3 top-1/2 -translate-y-1/2 text-soft" />
      <input type="search" className="field pl-9" aria-label={label} placeholder={label} value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

/** One row of filters above the content they filter. */
export const FilterBar = ({ children }: { children: ReactNode }) => <div role="group" aria-label="Filters" className="mb-4 flex flex-wrap items-end gap-3">{children}</div>;

export function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (value: T) => void }) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-full border border-holo/30 bg-midnight/60 p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}
          className={cx("rounded-full px-3 py-1 text-[13.5px] font-medium transition-colors", value === o.value ? "bg-violet/45 text-ink" : "text-soft hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------- overlays */

export function Modal({ open, onOpenChange, title, description, children, wide }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="animate-fade fixed inset-0 z-50 bg-[#0a0512]/75 backdrop-blur-sm" />
        <RDialog.Content
          {...(description ? {} : { "aria-describedby": undefined })}
          className={cx("glass animate-rise fixed inset-x-3 top-[max(4vh,16px)] z-50 mx-auto max-h-[92vh] overflow-y-auto !bg-violet-deep p-6", wide ? "max-w-3xl" : "max-w-lg")}
        >
          <div className="mb-4 flex items-start justify-between gap-4">
            <div>
              <RDialog.Title className="font-serif text-[23px] font-semibold leading-tight">{title}</RDialog.Title>
              {description && <RDialog.Description className="mt-1.5 text-soft">{description}</RDialog.Description>}
            </div>
            <RDialog.Close className="btn btn-ghost btn-icon shrink-0" aria-label="Close"><X size={17} /></RDialog.Close>
          </div>
          {children}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

export function ConfirmButton({ children, title, message, confirm, onConfirm, label, className, disabled }: {
  children: ReactNode;
  title: string;
  message: ReactNode;
  confirm: string;
  onConfirm: () => Promise<unknown>;
  /** Accessible name, needed when the button shows only an icon. */
  label?: string;
  className?: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <button type="button" aria-label={label} title={label} className={className ?? "btn btn-danger btn-sm"} disabled={disabled} onClick={() => { setError(null); setOpen(true); }}>{children}</button>
      <Modal open={open} onOpenChange={setOpen} title={title} description={message}>
        {error && <InlineError message={error} />}
        <div className="flex justify-end gap-2.5 pt-2">
          <button className="btn btn-ghost" onClick={() => setOpen(false)}>Keep it</button>
          <button className="btn btn-danger" disabled={busy} onClick={async () => {
            setBusy(true);
            try {
              await onConfirm();
              setOpen(false);
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}>{confirm}</button>
        </div>
      </Modal>
    </>
  );
}

export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <RTooltip.Provider delayDuration={200}>
      <RTooltip.Root>
        <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
        <RTooltip.Portal>
          <RTooltip.Content sideOffset={6} collisionPadding={12} className="animate-fade z-[60] max-w-xs rounded-xl border border-holo/35 bg-violet-deep px-3 py-2 text-[13.5px] leading-snug text-ink shadow-panel">
            {content}
          </RTooltip.Content>
        </RTooltip.Portal>
      </RTooltip.Root>
    </RTooltip.Provider>
  );
}

export const Hint = ({ text }: { text: string }) => (
  <Tooltip content={text}>
    <button type="button" aria-label={text} className="text-soft hover:text-gold"><Info size={16} /></button>
  </Tooltip>
);

export function Tabs({ value, onChange, tabs, children, label }: { value: string; onChange: (value: string) => void; tabs: { value: string; label: string }[]; children: ReactNode; label: string }) {
  return (
    <RTabs.Root value={value} onValueChange={onChange}>
      <RTabs.List aria-label={label} className="mb-5 flex gap-1 overflow-x-auto border-b border-holo/20">
        {tabs.map((t) => (
          <RTabs.Trigger key={t.value} value={t.value}
            className="relative whitespace-nowrap rounded-lg px-4 py-2.5 font-medium -outline-offset-2 text-soft transition-colors after:absolute after:inset-x-3 after:-bottom-px after:h-0.5 after:rounded-full hover:text-ink data-[state=active]:text-ink data-[state=active]:after:bg-gradient-to-r data-[state=active]:after:from-magenta data-[state=active]:after:to-gold">
            {t.label}
          </RTabs.Trigger>
        ))}
      </RTabs.List>
      {children}
    </RTabs.Root>
  );
}
export const TabPanel = ({ value, children }: { value: string; children: ReactNode }) => <RTabs.Content value={value} className="outline-none">{children}</RTabs.Content>;

/* --------------------------------------------------------------- states */

export function EmptyState({ title, children, action, icon: Icon = Inbox }: { title: string; children?: ReactNode; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <Icon aria-hidden size={38} strokeWidth={1.3} className="mb-4 text-holo" />
      <h3 className="font-serif text-xl font-semibold">{title}</h3>
      {children && <div className="mt-2 max-w-[52ch] text-soft">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2.5">{action}</div>}
    </div>
  );
}

export function LoadingState({ label = "Loading", rows = 4 }: { label?: string; rows?: number }) {
  return (
    <div role="status" className="space-y-3 py-2">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-9" style={{ width: `${100 - (i % 3) * 9}%` }} />)}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const e = error as ApiError;
  return (
    <div role="alert" className="flex flex-col items-center px-6 py-10 text-center">
      <ShieldAlert aria-hidden size={36} strokeWidth={1.4} className="mb-3 text-bad" />
      <h3 className="font-serif text-xl font-semibold">{e.status === 404 ? "Not found" : "This could not be loaded"}</h3>
      <p className="mt-1.5 max-w-[56ch] text-soft">{e.message}</p>
      {e.requestId && <p className="mt-2 font-mono text-[12.5px] text-muted">Request {e.requestId}</p>}
      {retry && <button className="btn btn-ghost mt-5" onClick={retry}><RotateCcw size={16} /> Try again</button>}
    </div>
  );
}

export const InlineError = ({ message }: { message: string }) => (
  <p role="alert" className="my-3 flex items-start gap-2 rounded-xl border border-bad/45 bg-[#4d1124]/60 px-3.5 py-2.5 text-[#ffd0d4]">
    <AlertTriangle aria-hidden size={17} className="mt-0.5 shrink-0" />
    <span className="min-w-0 break-words">{message}</span>
  </p>
);

/** Shows loading and error states; renders children once there is data. */
export function Loaded<T>({ query, children, rows }: {
  query: { data?: T; error: unknown; isLoading: boolean; refetch?: () => unknown };
  children: (data: T) => ReactNode;
  rows?: number;
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <ErrorState error={query.error} retry={query.refetch ? () => void query.refetch?.() : undefined} />;
  return <LoadingState rows={rows} />;
}

/* --------------------------------------------------------------- toasts */

type Toast = { id: number; message: string; tone: "good" | "bad" };
const ToastContext = createContext<(message: string, tone?: "good" | "bad") => void>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const show = useCallback((message: string, tone: "good" | "bad" = "good") => {
    const id = Date.now() + Math.random();
    setToasts((list) => [...list.slice(-2), { id, message, tone }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 5000);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div role="status" aria-live="polite" className="fixed bottom-5 right-5 z-[70] flex max-w-[calc(100vw-40px)] flex-col gap-2.5">
        {toasts.map((t) => (
          <div key={t.id} className="glass animate-rise flex items-center gap-3 !bg-violet-deep px-4 py-3">
            {t.tone === "good" ? <CheckCircle2 aria-hidden size={18} className="text-good" /> : <AlertTriangle aria-hidden size={18} className="text-bad" />}
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
