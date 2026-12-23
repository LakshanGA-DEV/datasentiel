import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthForm } from "../form";

export const metadata: Metadata = { title: "Create a workspace" };
export default function Page() {
  return <Suspense><AuthForm mode="register" /></Suspense>;
}
