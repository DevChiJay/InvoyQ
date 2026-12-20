import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description?: React.ReactNode;
  /** The next step, usually a single Button. */
  action?: React.ReactNode;
  className?: string;
}

/** Shared empty / no-results state: what's missing and what to do next. */
export function EmptyState({ icon: Icon, title, description, action, className }: EmptyStateProps) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 px-4 py-12 text-center", className)}>
      <div className="flex size-16 items-center justify-center rounded-full bg-accent-soft text-accent-fg">
        <Icon className="size-8" aria-hidden="true" />
      </div>
      <h2 className="text-h2">{title}</h2>
      {description && <p className="max-w-sm text-body text-fg-muted">{description}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}
