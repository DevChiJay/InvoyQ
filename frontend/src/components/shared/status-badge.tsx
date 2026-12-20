import { Badge } from "@/components/ui/badge";
import { formatStatus, getStatusVariant, type StatusVariant } from "@/lib/format";
import { cn } from "@/lib/utils";

// The dot carries the status colour (3:1+ on surface); the chip text uses the text-safe tone.
const DOT: Record<StatusVariant, string> = {
  success: "bg-success-icon",
  info: "bg-info",
  warning: "bg-warning-icon",
  danger: "bg-danger",
  muted: "bg-fg-subtle",
  outline: "bg-fg-subtle",
};

/** Invoice / payment status chip. The colour mapping lives in lib/format.ts:getStatusVariant. */
export function StatusBadge({ status, className }: { status: string; className?: string }) {
  const variant = getStatusVariant(status);
  return (
    <Badge variant={variant} className={cn("capitalize", className)}>
      <span aria-hidden="true" className={cn("size-1.5 rounded-full", DOT[variant])} />
      {formatStatus(status)}
    </Badge>
  );
}
