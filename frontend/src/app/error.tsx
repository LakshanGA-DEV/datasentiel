"use client";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="grid min-h-screen place-items-center px-6 text-center">
      <div><h1 className="font-serif text-[34px] font-semibold">This page stopped working</h1><p className="mt-2 max-w-[52ch] text-soft">Your data is not affected. Try again, or reload the page.</p>{error.digest && <p className="mt-2 font-mono text-[13px] text-muted">{error.digest}</p>}<button className="btn btn-primary mt-6" onClick={reset}>Try again</button></div>
    </main>
  );
}
