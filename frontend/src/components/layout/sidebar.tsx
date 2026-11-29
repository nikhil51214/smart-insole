"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, AudioWaveform, BarChart3, Database, FileText, FlaskConical, Footprints, Gauge, LayoutDashboard,
  Settings, ShieldAlert, TrendingDown, Upload } from "lucide-react";
import { cn } from "@/lib/utils";

/** Navigation follows the analysis workflow: recordings in, per-recording analysis, comparison across films, lab tools and output. */
export const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard, group: "Recordings" },
  { href: "/experiments", label: "Experiments", icon: Database, group: "Recordings" },
  { href: "/upload", label: "Upload", icon: Upload, group: "Recordings" },
  { href: "/signal", label: "Signal analysis", icon: AudioWaveform, group: "Per recording" },
  { href: "/taps", label: "Tap detection", icon: Activity, group: "Per recording" },
  { href: "/anomaly", label: "Anomaly detection", icon: ShieldAlert, group: "Per recording" },
  { href: "/drift", label: "Drift compensation", icon: TrendingDown, group: "Per recording" },
  { href: "/comparison", label: "Material comparison", icon: BarChart3, group: "Across films" },
  { href: "/optimization", label: "Material optimisation", icon: Gauge, group: "Across films" },
  { href: "/synthetic", label: "Synthetic data lab", icon: FlaskConical, group: "Lab and output" },
  { href: "/gait", label: "Gait monitoring", icon: Footprints, group: "Lab and output", tag: "Future" },
  { href: "/reports", label: "Reports", icon: FileText, group: "Lab and output" },
  { href: "/settings", label: "Settings", icon: Settings, group: "Lab and output" },
];

export function BrandMark({ className }: { className?: string }) {
  // a press pulse followed by its release pulse, the shape every tap leaves on the oscilloscope
  return (
    <svg viewBox="0 0 32 20" className={className} aria-hidden="true">
      <path d="M1 12h7l2.2-9 2.6 15 2.2-6H31" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Sidebar({ onNavigate, footer }: { onNavigate?: () => void; footer?: React.ReactNode }) {
  const pathname = usePathname();
  const groups = NAV.reduce<Record<string, typeof NAV>>((acc, n) => ((acc[n.group] ||= []).push(n), acc), {});
  return (
    <nav className="flex h-full flex-col border-r bg-sidebar text-sidebar-foreground" aria-label="Main navigation">
      <Link href="/" onClick={onNavigate} className="flex items-center gap-3 px-5 pb-4 pt-5">
        <BrandMark className="h-5 w-8 text-primary" />
        <span className="leading-tight">
          <span className="block text-[15px] font-semibold">Insole Analytics</span>
          <span className="block text-xs text-sidebar-muted">PVDF–BaTiO₃ test bench</span>
        </span>
      </Link>
      <div className="flex-1 space-y-5 overflow-y-auto px-3 pb-4 pt-2">
        {Object.entries(groups).map(([group, items]) => (
          <div key={group}>
            <p className="px-3 pb-1 text-xs font-medium text-sidebar-muted">{group}</p>
            <ul className="space-y-px">
              {items.map(({ href, label, icon: Icon, tag }) => {
                const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
                return (
                  <li key={href}>
                    <Link href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
                      className={cn("relative flex items-center gap-2.5 rounded-md px-3 py-[7px] text-[13.5px] transition-colors",
                        active ? "bg-sidebar-accent font-medium text-accent-foreground before:absolute before:inset-y-1.5 before:left-0 before:w-[3px] before:rounded-full before:bg-primary"
                          : "text-sidebar-foreground/80 hover:bg-muted hover:text-sidebar-foreground")}>
                      <Icon className={cn("h-4 w-4 shrink-0", active ? "text-primary" : "text-sidebar-muted")} aria-hidden="true" />
                      <span className="flex-1">{label}</span>
                      {tag && <span className="rounded border px-1.5 text-[11px] text-sidebar-muted">{tag}</span>}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      {footer && <div className="border-t px-4 py-3">{footer}</div>}
    </nav>
  );
}
