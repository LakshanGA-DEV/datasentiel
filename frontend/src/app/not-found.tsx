import Link from "next/link";
import { Mark } from "@/components/shell/brand";

export default function NotFound() {
  return (
    <main className="grid min-h-screen place-items-center px-6 text-center">
      <div><Mark size={56} className="mx-auto" /><h1 className="mt-6 font-serif text-[34px] font-semibold">This page does not exist</h1><p className="mt-2 text-soft">The address may be mistyped, or the item was removed.</p><Link href="/" className="btn btn-primary mt-6">Back to the Command Center</Link></div>
    </main>
  );
}
