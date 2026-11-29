import * as React from "react";
import { cn } from "@/lib/utils";

/** Wide tables scroll inside a keyboard-focusable region with an accessible name. */
export const Table = ({ className, label, ...p }: React.HTMLAttributes<HTMLTableElement> & { label?: string }) => (
  <div className="relative w-full overflow-x-auto focus-visible:ring-2 focus-visible:ring-ring" tabIndex={0} role="region" aria-label={label || "Table"}>
    <table className={cn("w-full caption-bottom text-[13px] tabular", className)} {...p} />
  </div>
);
export const THead = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <thead className={cn("[&_tr]:border-b [&_tr]:border-foreground/15 [&_tr:hover]:bg-transparent", className)} {...p} />;
export const TBody = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <tbody className={cn("[&_tr:last-child]:border-0", className)} {...p} />;
export const TR = ({ className, ...p }: React.HTMLAttributes<HTMLTableRowElement>) => <tr className={cn("border-b transition-colors hover:bg-muted/60", className)} {...p} />;
export const TH = ({ className, ...p }: React.ThHTMLAttributes<HTMLTableCellElement>) => <th className={cn("h-9 px-3 text-left align-bottom text-xs font-medium text-muted-foreground", className)} {...p} />;
export const TD = ({ className, ...p }: React.TdHTMLAttributes<HTMLTableCellElement>) => <td className={cn("px-3 py-2 align-middle", className)} {...p} />;
