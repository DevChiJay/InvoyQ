"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { isAxiosError } from "axios";
import { AlertCircle, CheckCircle2, Clock, FileQuestion, Loader2, Lock } from "lucide-react";
import { Logo } from "@/components/shared/logo";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { payAPI } from "@/lib/api";
import { formatCurrency, formatDate } from "@/lib/format";
import { formatErrorMessage } from "@/lib/utils";
import type { PublicInvoice } from "@/types/api";

const POLL_INTERVAL_MS = 3000;
const POLL_ATTEMPTS = 10; // about 30 seconds

type Returned = "none" | "confirming" | "processing" | "failed" | "mismatch";

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export function PayShell({ children }: { children: React.ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col items-center gap-6 bg-canvas px-4 py-6 sm:py-12">
      <div className="w-full max-w-lg flex-1">{children}</div>
      <footer className="flex items-center gap-2 text-sm text-fg-muted">
        Invoice by <Logo />
      </footer>
    </main>
  );
}

function Message({ icon: Icon, title, text, action }: {
  icon: typeof Clock; title: string; text: string; action?: React.ReactNode;
}) {
  return (
    <PayShell>
      <Card className="items-center gap-3 px-6 py-10 text-center">
        <Icon className="size-8 text-fg-subtle" aria-hidden="true" />
        <h1 className="text-xl font-bold">{title}</h1>
        <p className="text-fg-muted">{text}</p>
        {action}
      </Card>
    </PayShell>
  );
}

export function PayClient({ token }: { token: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  // Paystack appends both `reference` and `trxref`. They only say which payment to ask about.
  const reference = searchParams.get("reference") || searchParams.get("trxref");
  const [invoice, setInvoice] = useState<PublicInvoice | null>(null);
  const [loadError, setLoadError] = useState<"missing" | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [returned, setReturned] = useState<Returned>(reference ? "confirming" : "none");
  const [email, setEmail] = useState("");
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logged = useRef(false);

  useEffect(() => {
    let cancelled = false;
    payAPI
      .get(token)
      .then(({ data }) => {
        if (cancelled) return;
        setInvoice((current) => current ?? data);
        if (!logged.current && !reference) {
          logged.current = true;
          payAPI.opened(token).catch(() => {});
        }
      })
      .catch((err) => {
        if (!cancelled) setLoadError(isAxiosError(err) && err.response?.status === 404 ? "missing" : "failed");
      });
    return () => {
      cancelled = true;
    };
  }, [token, reference, attempt]);

  useEffect(() => {
    if (!reference) return;
    let cancelled = false;
    const confirm = async () => {
      for (let i = 0; i < POLL_ATTEMPTS && !cancelled; i++) {
        try {
          const { data } = await payAPI.status(token, reference);
          if (cancelled) return;
          if (data.result === "success") {
            setInvoice(data.invoice);
            setReturned("none");
            router.replace(`/pay/${token}`, { scroll: false }); // a reload shouldn't ask again
            return;
          }
          if (data.result === "failed" || data.result === "mismatch") return setReturned(data.result);
        } catch (err) {
          if (isAxiosError(err) && err.response?.status === 404) return setReturned("failed");
          // Anything else says nothing about the payment: keep asking.
        }
        await wait(POLL_INTERVAL_MS);
      }
      if (!cancelled) setReturned("processing");
    };
    void confirm();
    return () => {
      cancelled = true;
    };
  }, [token, reference, router]);

  // Coming back with the browser's Back button restores this page with the button still busy.
  useEffect(() => {
    const reset = (event: PageTransitionEvent) => {
      if (event.persisted) setPaying(false);
    };
    window.addEventListener("pageshow", reset);
    return () => window.removeEventListener("pageshow", reset);
  }, []);

  if (loadError === "missing") {
    return <Message icon={FileQuestion} title="Invoice not found" text="The link may have been cut off. Ask the business to send it again." />;
  }
  if (loadError && !invoice) {
    return (
      <Message
        icon={AlertCircle}
        title="This invoice didn't load"
        text="Check your connection, then try again."
        action={
          <Button
            onClick={() => {
              setLoadError(null);
              setAttempt((n) => n + 1);
            }}
          >
            Try again
          </Button>
        }
      />
    );
  }
  if (!invoice) {
    return (
      <PayShell>
        <Skeleton className="h-96 w-full rounded-lg" />
      </PayShell>
    );
  }

  const money = (value: string) => formatCurrency(value, invoice.currency);
  const paid = invoice.payment_state === "paid";
  const partPaid = invoice.payment_state === "part_paid";

  const pay = async (event: React.FormEvent) => {
    event.preventDefault();
    setPaying(true);
    setError(null);
    try {
      const { data } = await payAPI.checkout(token, invoice.needs_email ? email.trim() : undefined);
      window.location.assign(data.authorization_url);
    } catch (err) {
      setPaying(false);
      const detail = isAxiosError(err) ? err.response?.data?.detail : undefined;
      setError(formatErrorMessage(detail, "Checkout didn't open. Please try again."));
    }
  };

  return (
    <PayShell>
      <Card className="gap-0 overflow-hidden py-0">
        <header className="flex items-center gap-3 px-5 py-5 sm:px-6">
          {invoice.business_logo_url && (
            // eslint-disable-next-line @next/next/no-img-element -- vendor-uploaded logo from any host
            <img src={invoice.business_logo_url} alt="" className="size-12 shrink-0 rounded-md object-contain" />
          )}
          <div className="min-w-0">
            <h1 className="truncate text-[17px] leading-6 font-semibold">{invoice.business_name}</h1>
            <p className="text-sm text-fg-muted">
              Invoice {invoice.number}
              {invoice.due_date && !paid ? `, due ${formatDate(invoice.due_date)}` : ""}
            </p>
          </div>
        </header>

        <div className="border-y border-line px-5 py-6 sm:px-6">
          {paid ? (
            <div role="status" className="flex items-center gap-3">
              <CheckCircle2 className="size-8 shrink-0 text-success-icon" aria-hidden="true" />
              <div>
                <p className="text-xl font-bold text-success-fg">Paid</p>
                <p className="text-sm text-fg-muted">
                  {money(invoice.total)}
                  {invoice.paid_at ? ` on ${formatDate(invoice.paid_at)}` : ""}
                </p>
              </div>
            </div>
          ) : (
            <>
              <p className="text-sm text-fg-muted">{partPaid ? "Balance due" : "Amount due"}</p>
              <p className="text-[32px] leading-10 font-extrabold tracking-tight tabular-nums">{money(invoice.balance_due)}</p>
              {partPaid && (
                <p className="mt-1 text-sm text-fg-muted">
                  {money(invoice.amount_paid)} of {money(invoice.total)} already paid
                </p>
              )}
            </>
          )}
        </div>

        <ul className="divide-y divide-line px-5 sm:px-6">
          {invoice.items.map((item, index) => (
            <li key={index} className="flex items-start justify-between gap-4 py-3 text-sm">
              <span className="min-w-0 break-words">
                {item.description}
                {" "}
                <span className="whitespace-nowrap text-fg-muted">× {Number(item.quantity)}</span>
              </span>
              <span className="shrink-0 font-semibold tabular-nums">{money(item.amount)}</span>
            </li>
          ))}
          <li className="flex justify-between gap-4 py-3 font-semibold">
            <span>Total</span>
            <span className="tabular-nums">{money(invoice.total)}</span>
          </li>
        </ul>

        {!paid && (
          <div className="space-y-4 border-t border-line px-5 py-5 sm:px-6" aria-live="polite">
            {returned === "confirming" && (
              <p className="flex items-center gap-2 text-fg-muted">
                <Loader2 className="size-5 animate-spin" /> Confirming your payment...
              </p>
            )}
            {returned === "processing" && (
              <Alert variant="info">
                <Clock />
                <AlertDescription>
                  Your payment hasn&apos;t been confirmed yet. If you were charged, don&apos;t pay again. This page will show it
                  as paid soon.
                </AlertDescription>
              </Alert>
            )}
            {returned === "mismatch" && (
              <Alert variant="warning">
                <AlertCircle />
                <AlertDescription>
                  We couldn&apos;t match this payment to the invoice. Don&apos;t pay again. Contact {invoice.business_name} with
                  your Paystack receipt.
                </AlertDescription>
              </Alert>
            )}
            {returned === "failed" && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>That payment didn&apos;t go through. You can try again.</AlertDescription>
              </Alert>
            )}

            {(returned === "none" || returned === "failed" || returned === "processing") &&
              (invoice.payable ? (
                <form onSubmit={pay} className="space-y-4">
                  {invoice.needs_email && (
                    <div className="space-y-2">
                      <Label htmlFor="pay-email">Your email</Label>
                      <Input
                        id="pay-email"
                        type="email"
                        required
                        autoComplete="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        aria-describedby="pay-email-help"
                      />
                      <p id="pay-email-help" className="text-sm text-fg-muted">Paystack sends your receipt here.</p>
                    </div>
                  )}
                  {error && <p role="alert" className="text-sm text-danger-fg">{error}</p>}
                  <Button type="submit" size="lg" className="w-full" variant={returned === "processing" ? "outline" : "default"} disabled={paying}>
                    {paying && <Loader2 className="animate-spin" />}
                    Pay {money(invoice.balance_due)}
                  </Button>
                  <p className="flex items-center justify-center gap-1.5 text-sm text-fg-muted">
                    <Lock className="size-4" aria-hidden="true" /> Secure payment by Paystack
                  </p>
                  <p className="text-center text-sm text-fg-muted">
                    Checkout shows Devchi Digital Ltd, the company behind InvoyQ. Your payment is for {invoice.business_name}.
                  </p>
                </form>
              ) : (
                <p className="text-fg-muted">
                  {invoice.cancelled
                    ? "This invoice was cancelled. There is nothing to pay."
                    : `This invoice can't be paid online right now. Please contact ${invoice.business_name}.`}
                </p>
              ))}
          </div>
        )}
      </Card>
    </PayShell>
  );
}
