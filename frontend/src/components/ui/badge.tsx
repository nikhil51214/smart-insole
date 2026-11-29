import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-px text-xs font-medium", {
  variants: {
    variant: {
      default: "bg-accent text-accent-foreground",
      secondary: "bg-secondary text-secondary-foreground",
      outline: "border text-foreground",
      success: "bg-emerald-50 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300",
      warning: "bg-warning-surface text-warning",
      destructive: "bg-red-50 text-red-800 dark:bg-red-500/15 dark:text-red-300",
      // synthetic data is marked with a hatch so it never reads as a measurement, even in greyscale
      synthetic: "border border-violet-300 text-violet-800 [background:repeating-linear-gradient(135deg,transparent_0_4px,rgb(139_92_246/0.12)_4px_6px)] dark:border-violet-400/40 dark:text-violet-200",
    },
  },
  defaultVariants: { variant: "default" },
});

export function Badge({ className, variant, ...props }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
