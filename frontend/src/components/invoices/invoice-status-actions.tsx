"use client";

import { Ban, CircleCheck, FileText, MoreHorizontal, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useInvoiceStatus } from "@/lib/hooks/use-invoices";
import type { Invoice } from "@/types/api";

/** "Mark as paid", with the rarer status changes behind a menu. Each one can be undone. */
export function InvoiceStatusActions({ invoice }: { invoice: Invoice }) {
  const { change, isPending } = useInvoiceStatus(invoice.id);
  const { status } = invoice;
  const sent = status === "sent" || status === "overdue";
  const paidOnline = Number(invoice.amount_paid ?? 0) > 0;
  const paidInFullOnline = paidOnline && Number(invoice.amount_paid) >= Number(invoice.total ?? 0);
  const menu = [
    sent && !paidOnline && { action: "undo_share" as const, label: "Move back to draft", icon: FileText },
    status === "paid" && !paidInFullOnline && { action: "mark_unpaid" as const, label: "Mark as not paid", icon: RotateCcw },
    status === "cancelled" && { action: "reopen" as const, label: "Reopen invoice", icon: RotateCcw },
    (sent || status === "draft") && !paidOnline && { action: "cancel" as const, label: "Cancel invoice", icon: Ban },
  ].filter((item) => item !== false);

  return (
    <>
      {(sent || status === "draft") && (
        <Button variant="outline" size="sm" onClick={() => void change("mark_paid")} disabled={isPending}>
          <CircleCheck className="h-4 w-4" />
          Mark as paid
        </Button>
      )}
      {menu.length > 0 && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" disabled={isPending} aria-label="More status changes">
              <MoreHorizontal className="h-4 w-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            {menu.map(({ action, label, icon: Icon }) => (
              <DropdownMenuItem key={action} onSelect={() => void change(action)}>
                <Icon className="h-4 w-4" />
                {label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </>
  );
}
