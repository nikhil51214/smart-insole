"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Menu, Moon, Sun, X } from "lucide-react";
import { useTheme } from "next-themes";
import { api, API_URL, ApiError } from "@/services/api";
import { cn } from "@/lib/utils";
import { BrandMark, Sidebar } from "./sidebar";
import { Hint } from "@/components/ui/misc";

function ApiStatus() {
  const [state, setState] = useState<"checking" | "ok" | "degraded" | "down">("checking");
  useEffect(() => {
    let alive = true;
    const check = () => api.health().then((h) => alive && setState(h.status === "ok" ? "ok" : "degraded"))
      .catch((e) => alive && setState(e instanceof ApiError && e.status === 503 ? "degraded" : "down"));
    check();
    const t = setInterval(check, 15000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  const color = { checking: "bg-zinc-400", ok: "bg-emerald-600", degraded: "bg-amber-500", down: "bg-red-600" }[state];
  const label = { checking: "Checking the API", ok: "API connected", degraded: "Database unreachable", down: "API unreachable" }[state];
  return (
    <Hint content={<span>{label}<br /><span className="text-muted-foreground">{API_URL}</span></span>}>
      <span className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground" data-testid="api-status" role="status">
        <span className={cn("h-2 w-2 shrink-0 rounded-full", color)} aria-hidden="true" />{label}
      </span>
    </Hint>
  );
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const dark = mounted && resolvedTheme === "dark";
  return (
    <button aria-label={dark ? "Switch to light mode" : "Switch to dark mode"} onClick={() => setTheme(dark ? "light" : "dark")}
      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground">
      {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const footer = <div className="flex items-center justify-between gap-2"><ApiStatus /><ThemeToggle /></div>;
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-card focus:px-3 focus:py-2 focus:shadow">Skip to content</a>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 lg:block"><Sidebar footer={footer} /></aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw]"><Sidebar onNavigate={() => setOpen(false)} footer={footer} />
            <button aria-label="Close menu" className="absolute right-3 top-5 rounded-md p-1 text-muted-foreground hover:bg-muted" onClick={() => setOpen(false)}><X className="h-5 w-5" /></button></aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-60">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-card/95 px-4 backdrop-blur lg:hidden">
          <button aria-label="Open menu" className="rounded-md p-1 hover:bg-muted" onClick={() => setOpen(true)}><Menu className="h-5 w-5" /></button>
          <Link href="/" className="flex items-center gap-2 font-semibold"><BrandMark className="h-4 w-7 text-primary" />Insole Analytics</Link>
          <div className="flex-1" />
          <ThemeToggle />
        </header>
        <main id="main" className="mx-auto w-full max-w-[1360px] flex-1 px-4 pb-12 pt-6 md:px-8 lg:pt-8">{children}</main>
      </div>
    </div>
  );
}
