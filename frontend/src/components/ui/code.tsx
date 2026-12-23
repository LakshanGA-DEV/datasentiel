"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { cx } from "@/lib/cx";

export function CopyButton({ text, label = "Copy", className }: { text: string; label?: string; className?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  return (
    <button type="button" className={cx("btn btn-ghost btn-sm", className)} onClick={async () => {
      try {
        await navigator.clipboard.writeText(text);
        setState("done");
      } catch {
        setState("failed");
      }
      setTimeout(() => setState("idle"), 1800);
    }}>
      {state === "done" ? <Check size={14} className="text-good" /> : <Copy size={14} />}
      <span aria-live="polite">{state === "done" ? "Copied" : state === "failed" ? "Select and copy by hand" : label}</span>
    </button>
  );
}

const KEYWORDS = /^(from|import|with|as|if|then|else|for|in|print|def|return|export|name|on|jobs|steps|uses|run|env|pip|datasentinel|curl|docker)$/;

/** Light highlighting: comments, strings, numbers and a few keywords. */
function paint(line: string) {
  const parts = line.split(/(#.*$|"[^"]*"|'[^']*'|\b\d+(?:\.\d+)?\b|[A-Za-z_][\w-]*)/g);
  return parts.map((part, i) => {
    const tone = part.startsWith("#") ? "text-muted" : /^["']/.test(part) ? "text-gold" : /^\d/.test(part) ? "text-coral" : KEYWORDS.test(part) ? "text-holo" : "";
    return tone ? <span key={i} className={tone}>{part}</span> : part;
  });
}

export function CodeBlock({ code, title }: { code: string; title: string }) {
  return (
    <figure className="overflow-hidden rounded-2xl border border-holo/25 bg-[#0d0716]">
      <figcaption className="flex items-center justify-between gap-3 border-b border-holo/15 bg-violet-deep/50 py-1.5 pl-4 pr-1.5 text-[13.5px] text-soft">
        <span className="truncate font-medium">{title}</span>
        <CopyButton text={code} />
      </figcaption>
      <pre tabIndex={0} aria-label={title} className="overflow-x-auto p-4 font-mono text-[13.5px] leading-relaxed">
        <code>{code.split("\n").map((line, i) => <span key={i} className="block min-h-[1.6em]">{paint(line)}</span>)}</code>
      </pre>
    </figure>
  );
}
