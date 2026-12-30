import type { ReactNode } from "react";
import { Mark } from "@/components/shell/brand";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="relative grid grid-cols-1 min-h-screen items-center lg:grid-cols-[minmax(440px,0.8fr)_1.2fr]">
      <div aria-hidden className="absolute inset-0 overflow-hidden">
        <div className="absolute inset-0 bg-[url(/scene/landscape-small.webp)] bg-cover bg-center md:bg-[url(/scene/landscape.webp)] md:bg-[66%_center]" />
        <div className="absolute inset-0 bg-[url(/scene/foreground-small.webp)] bg-cover bg-center md:bg-[url(/scene/foreground.webp)] md:bg-[66%_center]" />
        <div className="absolute inset-0 bg-[linear-gradient(90deg,rgb(18_11_27/0.94),rgb(18_11_27/0.8)_36%,transparent_66%)] max-lg:bg-midnight/80" />
      </div>
      <div className="relative mx-auto w-full max-w-[440px] px-6 py-10">
        <div className="mb-8 flex items-center gap-3"><Mark size={42} /><span className="text-[23px] font-bold tracking-tight">DataSentinel</span></div>
        {children}
        <p className="mt-6 text-sm text-soft"><a href="/landing.html" className="underline underline-offset-4 hover:text-ink">What DataSentinel does</a></p>
      </div>
    </main>
  );
}
