"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Field, InlineError } from "@/components/ui";
import { api, type Me } from "@/lib/api";

/** Only paths inside this app; anything else could send people elsewhere. */
export const safeNext = (next: string | null) => (next && /^\/(?![/\\])/.test(next) ? next : "/");

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const client = useQueryClient();
  const next = safeNext(useSearchParams().get("next"));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const creating = mode === "register";
  return (
    <>
      <h1 className="font-serif text-[34px] font-semibold leading-tight">{creating ? "Create your workspace" : "Sign in"}</h1>
      <p className="mt-2 text-soft">Know whether your data is trustworthy before your models depend on it.</p>
      <form className="mt-7 space-y-4" onSubmit={async (event) => {
        event.preventDefault();
        const body = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
        setBusy(true);
        setError(null);
        try {
          const me = await api<Me>(`/auth/${mode}`, { method: "POST", body });
          client.clear();
          client.setQueryData(["me"], me);
          router.replace(next);
        } catch (e) {
          setError((e as Error).message);
          setBusy(false);
        }
      }}>
        {creating && <Field label="Your name">{(p) => <input {...p} name="name" className="field" autoComplete="name" required maxLength={120} />}</Field>}
        <Field label="E-mail address">{(p) => <input {...p} name="email" type="email" className="field" autoComplete="email" required maxLength={254} />}</Field>
        <Field label="Password" help={creating ? "At least 10 characters." : undefined}>{(p) => <input {...p} name="password" type="password" className="field" autoComplete={creating ? "new-password" : "current-password"} required minLength={creating ? 10 : 1} maxLength={200} />}</Field>
        {creating && <Field label="Workspace name">{(p) => <input {...p} name="workspace" className="field" defaultValue="My workspace" required maxLength={120} />}</Field>}
        {error && <InlineError message={error} />}
        <button className="btn btn-primary w-full" disabled={busy}>{busy ? "One moment" : creating ? "Create workspace" : "Sign in"}</button>
      </form>
      <p className="mt-6 text-soft">
        {creating ? "Already have an account? " : "New here? "}
        <Link className="font-medium text-gold underline" href={creating ? "/login" : "/register"}>{creating ? "Sign in" : "Create a workspace"}</Link>
      </p>
    </>
  );
}
