"use client";

import {
  Bell, BookOpen, ChevronsLeft, ChevronsRight, Code2, Database, FileCheck2, FileText, Gauge, GitBranch, Home, LineChart, LogOut, Menu, Plug,
  Radar, Search, Settings, ShieldCheck, SlidersHorizontal, X, type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Dialog as RDialog, DropdownMenu } from "radix-ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type Notifications, type SearchHit } from "@/lib/api";
import { ago } from "@/lib/format";
import { useDebounced, useMe } from "@/lib/hooks";
import { cx, ErrorState } from "../ui";
import { Mark } from "./brand";
import { Scene } from "./scene";

const NAV: { href: string; label: string; icon: LucideIcon }[] = [
  { href: "/", label: "Command Center", icon: Home },
  { href: "/datasets", label: "Datasets", icon: Database },
  { href: "/profiling", label: "Profiling", icon: LineChart },
  { href: "/contracts", label: "Contracts", icon: FileCheck2 },
  { href: "/drift", label: "Drift Analysis", icon: Gauge },
  { href: "/anomalies", label: "Anomalies", icon: Radar },
  { href: "/reports", label: "Quality Reports", icon: FileText },
  { href: "/policies", label: "Quality Policies", icon: ShieldCheck },
  { href: "/lineage", label: "Lineage", icon: GitBranch },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/developer", label: "Developer Toolkit", icon: Code2 },
  { href: "/guide", label: "Guide", icon: BookOpen },
  { href: "/settings", label: "Settings", icon: Settings },
];

const isActive = (pathname: string, href: string) => (href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`));

function NavList({ narrow, onNavigate }: { narrow?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="relative space-y-1 px-3">
      {NAV.map(({ href, label, icon: Icon }) => {
        const current = isActive(pathname, href);
        return (
          <Link key={href} href={href} onClick={onNavigate} aria-current={current ? "page" : undefined} title={narrow ? label : undefined}
            className={cx(
              "group relative flex min-h-[42px] items-center gap-3.5 rounded-full px-4 text-[15px] transition duration-200",
              narrow && "justify-center px-0",
              current
                ? "bg-[linear-gradient(100deg,#6a24c9,#97309b_62%,#b7603f)] font-semibold text-white shadow-[inset_0_1px_0_rgb(255_255_255/0.3),0_10px_26px_-10px_rgb(237_79_203/0.75)]"
                : "text-soft hover:bg-violet/14 hover:text-ink",
            )}>
            <Icon aria-hidden size={19} strokeWidth={1.8} className={cx("shrink-0 transition-colors", current ? "text-white" : "text-holo group-hover:text-gold")} />
            <span className={narrow ? "sr-only" : undefined}>{label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

function Brand({ narrow }: { narrow?: boolean }) {
  return (
    <Link href="/" className={cx("relative flex items-center gap-3 px-5 pb-6 pt-6", narrow && "justify-center px-0")}>
      <Mark size={narrow ? 34 : 38} />
      {!narrow && (
        <span>
          <span className="block text-[20px] font-bold leading-tight tracking-tight">DataSentinel</span>
          <span className="block text-[13px] text-soft">Data reliability platform</span>
        </span>
      )}
      <span className="sr-only">{narrow ? "DataSentinel, Command Center" : "Command Center"}</span>
    </Link>
  );
}

const SidebarArt = () => (
  <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
    <div className="absolute -left-10 -top-9 h-[150px] w-[210px] bg-[url(/scene/bough.webp)] bg-contain bg-no-repeat opacity-60" />
    <div className="absolute -bottom-10 -left-6 h-[230px] w-[330px] bg-[url(/scene/bank.webp)] bg-contain bg-bottom bg-no-repeat opacity-75" />
    <div className="absolute inset-0 bg-[linear-gradient(rgb(22_12_34/0.35),rgb(22_12_34/0.82)_16%,rgb(22_12_34/0.82)_74%,rgb(22_12_34/0.2))]" />
  </div>
);

/* --------------------------------------------------------------- search */

const HIT_ICON: Record<SearchHit["type"], LucideIcon> = { dataset: Database, contract: FileCheck2, policy: ShieldCheck, analysis: FileText };
const hitHref = (hit: SearchHit) => ({ dataset: `/datasets/${hit.id}`, contract: `/contracts/${hit.id}`, policy: `/policies?policy=${hit.id}`, analysis: `/reports/${hit.id}` })[hit.type];

function GlobalSearch() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [index, setIndex] = useState(0);
  const term = useDebounced(text.trim(), 180);
  const hits = useQuery({ queryKey: ["search", term], queryFn: ({ signal }) => api<SearchHit[]>(`/search?q=${encodeURIComponent(term)}`, { signal }), enabled: open && term.length > 0 });
  const list = hits.data ?? [];
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const go = (hit: SearchHit | undefined) => {
    if (!hit) return;
    setOpen(false);
    setText("");
    router.push(hitHref(hit));
  };
  return (
    <RDialog.Root open={open} onOpenChange={setOpen}>
      <RDialog.Trigger className="flex min-h-[42px] min-w-0 flex-1 items-center gap-3 rounded-full border border-holo/35 bg-midnight/65 px-4 text-left text-soft backdrop-blur-md transition-colors hover:border-rose md:max-w-[510px]">
        <Search aria-hidden size={18} className="shrink-0" />
        <span className="truncate">Search datasets, analyses, contracts</span>
        <kbd className="ml-auto hidden rounded-lg bg-violet/35 px-2 py-0.5 font-sans text-[13px] text-ink sm:block">⌘K</kbd>
      </RDialog.Trigger>
      <RDialog.Portal>
        <RDialog.Overlay className="animate-fade fixed inset-0 z-50 bg-[#0a0512]/75 backdrop-blur-sm" />
        <RDialog.Content aria-describedby={undefined} className="glass animate-rise fixed inset-x-3 top-[10vh] z-50 mx-auto max-w-xl overflow-hidden !bg-violet-deep">
          <RDialog.Title className="sr-only">Search</RDialog.Title>
          <div className="flex items-center gap-3 border-b border-holo/20 px-5">
            <Search aria-hidden size={19} className="text-soft" />
            <input autoFocus role="combobox" aria-expanded={list.length > 0} aria-controls="search-hits" aria-activedescendant={list[index] ? `hit-${index}` : undefined} aria-label="Search"
              className="h-14 flex-1 bg-transparent text-[16px] outline-none placeholder:text-muted" placeholder="A name, or an analysis id" value={text}
              onChange={(e) => { setText(e.target.value); setIndex(0); }}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") { e.preventDefault(); setIndex((i) => Math.min(i + 1, list.length - 1)); }
                if (e.key === "ArrowUp") { e.preventDefault(); setIndex((i) => Math.max(i - 1, 0)); }
                if (e.key === "Enter") go(list[index]);
              }} />
          </div>
          <ul id="search-hits" role="listbox" aria-label="Results" className="max-h-[50vh] overflow-y-auto p-2">
            {list.map((hit, i) => {
              const Icon = HIT_ICON[hit.type];
              return (
                <li key={`${hit.type}${hit.id}`} id={`hit-${i}`} role="option" aria-selected={i === index} onMouseEnter={() => setIndex(i)} onClick={() => go(hit)}
                  className={cx("flex cursor-pointer items-center gap-3.5 rounded-xl px-3.5 py-2.5", i === index && "bg-violet/25")}>
                  <Icon aria-hidden size={19} className="shrink-0 text-holo" />
                  <span className="min-w-0"><span className="block truncate font-medium">{hit.title}</span><span className="block truncate text-[13.5px] text-soft">{hit.subtitle}</span></span>
                </li>
              );
            })}
          </ul>
          {!list.length && <p role="status" className="px-5 pb-6 pt-2 text-soft">{!term ? "Type a dataset, contract or policy name." : hits.isFetching ? "Searching" : hits.error ? hits.error.message : `Nothing matches “${term}”.`}</p>}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

/* ---------------------------------------------------------- top bar bits */

const menu = "glass animate-fade z-50 !bg-violet-deep p-2";
const LEVEL = { block: "bg-bad", failed: "bg-bad", warning: "bg-warn" } as const;

function NotificationBell() {
  const client = useQueryClient();
  const { data } = useQuery({ queryKey: ["notifications"], queryFn: () => api<Notifications>("/notifications"), refetchInterval: 30_000 });
  const unread = data?.unread ?? 0;
  return (
    <DropdownMenu.Root onOpenChange={(open) => {
      if (!open && unread) void api("/notifications/read", { method: "POST" }).then(() => client.invalidateQueries({ queryKey: ["notifications"] }));
    }}>
      <DropdownMenu.Trigger className="relative grid h-[42px] w-[42px] place-items-center rounded-full text-ink transition-colors hover:bg-violet/20" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}>
        <Bell size={21} strokeWidth={1.8} />
        {unread > 0 && <span className="tabular absolute right-0.5 top-0.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-[#c92a4e] px-1 text-[11.5px] font-bold text-white">{unread > 9 ? "9+" : unread}</span>}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={8} collisionPadding={12} className={cx(menu, "max-h-[70vh] w-[min(380px,calc(100vw-24px))] overflow-y-auto")}>
          <DropdownMenu.Label className="px-3 pb-2 pt-1.5 font-serif text-[17px] font-semibold">Notifications</DropdownMenu.Label>
          {data?.items.length ? data.items.map((n) => (
            <DropdownMenu.Item key={n.analysis_id} asChild>
              <Link href={`/reports/${n.analysis_id}`} className="flex gap-3 rounded-xl px-3 py-2.5 outline-none data-[highlighted]:bg-violet/25">
                <span aria-hidden className={cx("mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full", n.unread ? LEVEL[n.level] : "bg-plum")} />
                <span className="min-w-0"><span className="block font-medium">{n.title}</span><span className="block text-[13.5px] text-soft">{n.message} {ago(n.created_at)}</span></span>
              </Link>
            </DropdownMenu.Item>
          )) : <p className="px-3 pb-3 text-soft">Warnings, blocks and failed analyses of the last 30 days appear here.</p>}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

function UserMenu({ name, email, workspace }: { name: string; email: string; workspace: string }) {
  const router = useRouter();
  const client = useQueryClient();
  const item = "flex w-full items-center gap-3 rounded-xl px-3 py-2 outline-none data-[highlighted]:bg-violet/25";
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger aria-label="Account" className="grid h-[42px] w-[42px] shrink-0 place-items-center rounded-full border border-gold/60 bg-[linear-gradient(140deg,#5a22a8,#a3318e_60%,#b25a3c)] text-[16px] font-bold text-white">
        {name.charAt(0).toUpperCase()}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={8} collisionPadding={12} className={cx(menu, "w-64")}>
          <div className="px-3 pb-2.5 pt-1.5"><p className="font-semibold">{name}</p><p className="truncate text-[13.5px] text-soft">{email}</p><p className="truncate text-[13.5px] text-muted">{workspace}</p></div>
          <DropdownMenu.Item asChild><Link href="/settings" className={item}><SlidersHorizontal size={17} className="text-holo" /> Settings</Link></DropdownMenu.Item>
          <DropdownMenu.Item className={cx(item, "cursor-pointer")} onSelect={async () => {
            await api("/auth/logout", { method: "POST" }).catch(() => undefined);
            client.clear();
            router.replace("/login");
          }}><LogOut size={17} className="text-holo" /> Sign out</DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/* ---------------------------------------------------------------- shell */

const FOLD = "ds:sidebar";

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const me = useMe();
  const [narrow, setNarrow] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const main = useRef<HTMLElement>(null);
  const signedOut = (me.error as { status?: number } | null)?.status === 401;

  useEffect(() => {
    try {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- storage is only readable after hydration
      setNarrow(localStorage.getItem(FOLD) === "narrow");
    } catch {
      // Storage may be blocked; the sidebar then starts wide.
    }
  }, []);
  useEffect(() => {
    if (signedOut) router.replace(`/login${pathname === "/" ? "" : `?next=${encodeURIComponent(pathname)}`}`);
  }, [signedOut, router, pathname]);

  if (me.error && !signedOut) return <main className="grid min-h-screen place-items-center"><ErrorState error={me.error} retry={() => void me.refetch()} /></main>;
  if (!me.data) return <main className="grid min-h-screen place-items-center" role="status"><Mark size={52} className="animate-pulse" /><span className="sr-only">Loading DataSentinel</span></main>;
  const { user, workspace } = me.data;
  const fold = () => {
    setNarrow(!narrow);
    try {
      localStorage.setItem(FOLD, narrow ? "wide" : "narrow");
    } catch {
      // Not remembered; nothing else depends on it.
    }
  };
  return (
    <div className="relative min-h-screen">
      <a href="#content" className="btn btn-primary fixed left-4 top-3 z-[80] -translate-y-20 focus:translate-y-0">Skip to content</a>
      <Scene quiet={pathname !== "/"} />

      <aside className={cx("no-print fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-holo/18 bg-[#170d23]/80 backdrop-blur-xl transition-[width] duration-300 ease-out-expo lg:flex", narrow ? "w-[78px]" : "w-[250px]")}>
        <SidebarArt />
        <Brand narrow={narrow} />
        <div className="relative flex-1 overflow-y-auto pb-4"><NavList narrow={narrow} /></div>
        <button type="button" onClick={fold} aria-expanded={!narrow} className="relative m-3 flex items-center justify-center gap-2 rounded-full border border-holo/25 bg-midnight/75 py-2 text-[13.5px] text-soft hover:text-ink">
          {narrow ? <ChevronsRight size={17} /> : <><ChevronsLeft size={17} /> Collapse</>}
          {narrow && <span className="sr-only">Expand the sidebar</span>}
        </button>
      </aside>

      <RDialog.Root open={drawer} onOpenChange={setDrawer}>
        <RDialog.Portal>
          <RDialog.Overlay className="animate-fade fixed inset-0 z-40 bg-[#0a0512]/75" />
          <RDialog.Content aria-describedby={undefined} className="animate-fade fixed inset-y-0 left-0 z-50 w-[286px] overflow-y-auto border-r border-holo/25 bg-[#170d23] pb-10">
            <SidebarArt />
            <RDialog.Title className="sr-only">Menu</RDialog.Title>
            <Brand />
            <NavList onNavigate={() => setDrawer(false)} />
            <RDialog.Close aria-label="Close menu" className="btn btn-ghost btn-icon absolute right-3 top-4"><X size={18} /></RDialog.Close>
          </RDialog.Content>
        </RDialog.Portal>
      </RDialog.Root>

      <div className={cx("relative transition-[padding] duration-300 ease-out-expo", narrow ? "lg:pl-[78px]" : "lg:pl-[250px]")}>
        <header className="no-print sticky top-0 z-20 px-4 pt-3 sm:px-6 xl:px-8">
          <div className="flex items-center gap-2 sm:gap-3">
            <button type="button" className="btn btn-ghost btn-icon !min-h-[42px] !w-[42px] shrink-0 lg:hidden" aria-label="Open menu" onClick={() => setDrawer(true)}><Menu size={20} /></button>
            <GlobalSearch />
            <div className="ml-auto flex items-center gap-1.5 rounded-full border border-holo/20 bg-midnight/65 p-0.5 backdrop-blur-md sm:gap-2">
              <a href="/api/v1/docs" target="_blank" rel="noreferrer" className="btn btn-sm hidden hover:bg-violet/20 md:inline-flex"><Code2 size={17} /> API</a>
              <Link href="/guide" className="btn btn-sm hidden hover:bg-violet/20 md:inline-flex"><BookOpen size={17} /> Guide</Link>
              <NotificationBell />
              <UserMenu name={user.name} email={user.email} workspace={workspace.name} />
            </div>
          </div>
        </header>
        <main id="content" ref={main} tabIndex={-1} className="mx-auto max-w-[1640px] px-4 pb-16 outline-none sm:px-6 xl:px-8">
          <div key={pathname} className="animate-rise">{children}</div>
        </main>
      </div>
    </div>
  );
}

