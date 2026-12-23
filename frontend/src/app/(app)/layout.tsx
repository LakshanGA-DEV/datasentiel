import { Suspense, type ReactNode } from "react";
import { Shell } from "@/components/shell/shell";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense>
      <Shell>{children}</Shell>
    </Suspense>
  );
}
