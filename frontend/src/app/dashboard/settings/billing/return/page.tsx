"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { isAxiosError } from "axios";
import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { paymentsAPI } from "@/lib/api";
import { useRefreshPlan } from "@/lib/hooks/use-payments";
import { BILLING_HREF } from "@/constants/plans";

type Outcome = "confirming" | "success" | "processing" | "failed";

const POLL_INTERVAL_MS = 3000;
const POLL_ATTEMPTS = 10; // about 30 seconds

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function ReturnContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // Paystack appends both `reference` and `trxref`.
  const reference = searchParams.get("reference") || searchParams.get("trxref");
  const refreshPlan = useRefreshPlan();
  const [outcome, setOutcome] = useState<Outcome>(reference ? "confirming" : "failed");

  useEffect(() => {
    if (!reference) return;
    let cancelled = false;

    const finish = (next: Outcome) => {
      if (cancelled) return;
      setOutcome(next);
      void refreshPlan();
    };

    // Waits for the webhook: the plan is active once the summary says so.
    const pollUntilActive = async () => {
      for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt++) {
        await wait(POLL_INTERVAL_MS);
        if (cancelled) return;
        try {
          const { data } = await paymentsAPI.getSubscription();
          if (data.plan === "pro" && data.status === "active") return finish("success");
        } catch {
          // Keep polling; a blip shouldn't end the wait.
        }
      }
      finish("processing");
    };

    const confirm = async () => {
      try {
        const response = await paymentsAPI.verify(reference);
        if (response.status === 202) return pollUntilActive();
        const data = response.data;
        if ("payment_status" in data) {
          return finish(data.payment_status === "success" ? "success" : "failed");
        }
        return pollUntilActive();
      } catch (error) {
        // The payment isn't ours or Paystack rejected it: don't wait. A server or network error
        // says nothing about the payment, so give the webhook a chance instead.
        const status = isAxiosError(error) ? error.response?.status : undefined;
        if (status !== undefined && status >= 400 && status < 500) return finish("failed");
        return pollUntilActive();
      }
    };

    void confirm();
    return () => {
      cancelled = true;
    };
    // refreshPlan is a new function every render; the check must run once per reference.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reference]);

  // Success goes straight on to the billing page.
  useEffect(() => {
    if (outcome !== "success") return;
    const timer = setTimeout(() => router.replace(BILLING_HREF), 1500);
    return () => clearTimeout(timer);
  }, [outcome, router]);

  return (
    <div className="mx-auto max-w-md pt-8">
      <Card>
        <CardHeader className="items-center text-center">
          {outcome === "confirming" && <Loader2 className="h-10 w-10 animate-spin text-muted-foreground" aria-hidden="true" />}
          {outcome === "success" && <CheckCircle2 className="h-10 w-10 text-success" aria-hidden="true" />}
          {outcome === "processing" && <Clock className="h-10 w-10 text-warning" aria-hidden="true" />}
          {outcome === "failed" && <XCircle className="h-10 w-10 text-destructive" aria-hidden="true" />}
          <CardTitle role="status" aria-live="polite">
            {outcome === "confirming" && "Confirming your payment…"}
            {outcome === "success" && "You're on Pro"}
            {outcome === "processing" && "Still processing"}
            {outcome === "failed" && "Payment not completed"}
          </CardTitle>
          <CardDescription>
            {outcome === "confirming" && "This usually takes a few seconds. Please keep this page open."}
            {outcome === "success" && "Thanks. Taking you to your billing page."}
            {outcome === "processing" && "Still processing — we'll update your plan as soon as Paystack confirms."}
            {outcome === "failed" && "We couldn't confirm your payment. You can try again, or contact us if you were charged."}
          </CardDescription>
        </CardHeader>
        {outcome !== "confirming" && (
          <CardContent className="flex justify-center">
            <Button asChild variant={outcome === "failed" ? "default" : "outline"}>
              <Link href={BILLING_HREF}>{outcome === "failed" ? "Try again" : "Go to billing"}</Link>
            </Button>
          </CardContent>
        )}
      </Card>
    </div>
  );
}

export default function BillingReturnPage() {
  return (
    <Suspense fallback={null}>
      <ReturnContent />
    </Suspense>
  );
}
