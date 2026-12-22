"use client";

import { useState } from "react";
import Link from "next/link";
import { Check, CheckCircle2, Copy, ExternalLink, Landmark } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { formatCurrency, formatDate } from "@/lib/format";
import { usePayouts } from "@/lib/hooks/use-payouts";
import type { Invoice } from "@/types/api";

/** Online payment state of an invoice: its pay link, what has been paid, or how to turn links on. */
export function PayLinkCard({ invoice }: { invoice: Invoice }) {
  const { data: payouts } = usePayouts();
  const [copied, setCopied] = useState(false);
  const partPaid = invoice.payment_state === "part_paid";

  if (invoice.status === "paid") {
    if (!invoice.paid_at) return null;
    return (
      <Card className="flex-row items-center gap-3 border-success-line bg-success-soft px-6 py-4 shadow-none">
        <CheckCircle2 className="size-5 shrink-0 text-success-icon" aria-hidden="true" />
        <p className="font-semibold text-success-fg">Paid on {formatDate(invoice.paid_at)}</p>
      </Card>
    );
  }

  if (invoice.pay_url) {
    const url = invoice.pay_url;
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(url);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      } catch {
        toast.error("Couldn't copy the link. Select it and copy it yourself.");
      }
    };
    return (
      <Card className="gap-4 px-6 py-5">
        <div className="space-y-1">
          <h2 className="text-h3">{partPaid ? "Part-paid" : "Pay link"}</h2>
          <p className="text-sm text-fg-muted">
            {partPaid &&
              `${formatCurrency(invoice.amount_paid, invoice.currency)} received. ${formatCurrency(invoice.balance_due, invoice.currency)} still to pay. `}
            Your client can pay this invoice online. It&apos;s in the PDF, the email and the WhatsApp message too.
          </p>
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <code className="min-w-0 flex-1 truncate rounded-md bg-surface-sunken px-3 py-2.5 text-sm select-all">{url}</code>
          <div className="flex gap-3">
            <Button variant="outline" onClick={copy}>
              {copied ? <Check /> : <Copy />}
              {copied ? "Copied" : "Copy link"}
            </Button>
            <Button variant="ghost" asChild>
              <a href={url} target="_blank" rel="noopener noreferrer">
                <ExternalLink />
                Open
              </a>
            </Button>
          </div>
        </div>
      </Card>
    );
  }

  const canConnect = payouts?.available && payouts.status === "not_set_up" && invoice.currency === "NGN" && invoice.status !== "cancelled";
  if (!canConnect) return null;
  return (
    <Card className="flex-row flex-wrap items-center gap-4 px-6 py-5">
      <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-fg">
        <Landmark className="size-5" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-[1_1_280px]">
        <h2 className="text-h3">Let clients pay this invoice online</h2>
        <p className="text-sm text-fg-muted">Add your bank account once. Payments go straight to it.</p>
      </div>
      <Button asChild>
        <Link href="/dashboard/settings?tab=get-paid">Set up Get paid</Link>
      </Button>
    </Card>
  );
}
