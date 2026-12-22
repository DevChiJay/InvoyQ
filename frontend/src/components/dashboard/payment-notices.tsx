"use client";

import Link from "next/link";
import { CheckCircle2 } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { formatCurrency } from "@/lib/format";
import { useDismissPaymentNotices, usePaymentNotices } from "@/lib/hooks/use-payouts";

/** "Payment received" for online payments since the user last dismissed them. */
export function PaymentNotices() {
  const { data: notices } = usePaymentNotices();
  const dismiss = useDismissPaymentNotices();
  if (!notices?.length) return null;

  return (
    <Alert variant="success">
      <CheckCircle2 />
      <AlertTitle>{notices.length === 1 ? "Payment received" : `${notices.length} payments received`}</AlertTitle>
      <AlertDescription className="space-y-3">
        <ul className="space-y-1">
          {notices.slice(0, 3).map((n) => {
            const text = `${formatCurrency(n.amount, n.currency)} for invoice ${n.invoice_number}`;
            return (
              <li key={n.reference}>
                {n.invoice_id ? (
                  <Link href={`/dashboard/invoices/${n.invoice_id}`} className="underline underline-offset-4">
                    {text}
                  </Link>
                ) : (
                  text
                )}
              </li>
            );
          })}
          {notices.length > 3 && <li>and {notices.length - 3} more</li>}
        </ul>
        <Button size="sm" variant="outline" onClick={() => dismiss.mutate(notices.map((n) => n.reference))}>
          Dismiss
        </Button>
      </AlertDescription>
    </Alert>
  );
}
