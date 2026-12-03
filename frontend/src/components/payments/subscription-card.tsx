"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { AlertTriangle, Calendar, Crown, CreditCard, Loader2, Mail } from "lucide-react";
import {
  paymentErrorMessage,
  useCancelSubscription,
  useSubscription,
  useUpdateCardLink,
} from "@/lib/hooks/use-payments";
import { useUsage } from "@/lib/hooks/use-usage";
import { formatPlanDate, formatResetDate, proExtractionsPhrase } from "@/lib/plan";
import { FREE_EXTRACTIONS_PER_MONTH, FREE_INVOICES_PER_MONTH, PRO_PRICE_NGN_LABEL } from "@/constants/plans";
import type { UsageCounter } from "@/types/api";

interface SubscriptionCardProps {
  onUpgrade: () => void;
}

function UsageRow({ label, counter }: { label: string; counter: UsageCounter }) {
  const pct = counter.limit ? Math.min(100, Math.round((counter.used / counter.limit) * 100)) : 0;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-sm">
        <span>{label}</span>
        <span className="font-medium tabular-nums">
          {counter.used}
          {counter.limit !== null && ` of ${counter.limit}`} used
        </span>
      </div>
      {counter.limit !== null && (
        <Progress value={pct} aria-label={`${label}: ${counter.used} of ${counter.limit} used this month`} />
      )}
    </div>
  );
}

export function SubscriptionCard({ onUpgrade }: SubscriptionCardProps) {
  const { data: subscription, isLoading, isError } = useSubscription();
  const { data: usage } = useUsage();
  const cancelSubscription = useCancelSubscription();
  const updateCardLink = useUpdateCardLink();
  const [confirmingCancel, setConfirmingCancel] = useState(false);

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <Skeleton className="h-6 w-32" />
        </CardHeader>
        <CardContent className="space-y-3">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-4 w-full" />
          ))}
        </CardContent>
      </Card>
    );
  }

  if (isError || !subscription) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Plan</CardTitle>
          <CardDescription>We couldn&apos;t load your plan. Refresh the page to try again.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const isPro = subscription.plan === "pro";
  // Paystack still holds a subscription for this user (failed renewal, or a renewal we never heard about):
  // /subscribe would answer 409, so the way forward is Update card, whatever the plan says.
  const lapsedOpenSubscription = !isPro && subscription.has_open_subscription;
  const needsAttention = subscription.status === "attention" && (isPro || subscription.has_open_subscription);
  const cancelling = isPro && subscription.cancel_at_period_end;
  const renewing = isPro && !cancelling && !needsAttention && Boolean(subscription.next_charge_date);
  // Only a Paystack subscription that still renews (or is failing to) can be cancelled or have its card updated.
  // The cancel and update-card endpoints answer 503 while payments are off, so hide the buttons.
  const paymentsEnabled = usage?.payments_enabled ?? false;
  const managedByPaystack = (renewing || needsAttention) && paymentsEnabled;
  const proExtractions = proExtractionsPhrase(usage?.pro_extractions_limit);
  // What a Pro user actually has: the live counters say whether extractions are capped.
  const proExtractionsLive = usage?.plan === "pro" ? proExtractionsPhrase(usage.extractions.limit) : proExtractions;
  const periodEnd = formatPlanDate(subscription.current_period_end);

  const handleCancel = () => {
    cancelSubscription.mutate(undefined, {
      onSuccess: (updated) => {
        const until = formatPlanDate(updated.current_period_end);
        toast.success(until ? `Subscription cancelled. You keep Pro until ${until}.` : "Subscription cancelled.");
      },
      onError: (error) => toast.error(paymentErrorMessage(error)),
    });
  };

  const handleUpdateCard = () => {
    // Open the tab inside the click so the browser doesn't treat it as a popup, then point it at Paystack.
    const tab = window.open("about:blank", "_blank");
    updateCardLink.mutate(undefined, {
      onSuccess: (url) => {
        if (tab) {
          tab.opener = null;
          tab.location.href = url;
        } else {
          window.open(url, "_blank", "noopener,noreferrer");
        }
      },
      onError: (error) => {
        tab?.close();
        toast.error(paymentErrorMessage(error));
      },
    });
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            {isPro ? (
              <Crown className="h-5 w-5 text-warning" aria-hidden="true" />
            ) : (
              <CreditCard className="h-5 w-5 text-muted-foreground" aria-hidden="true" />
            )}
            <CardTitle>{isPro ? "Pro plan" : "Free plan"}</CardTitle>
          </div>
          {isPro && (
            <Badge variant={needsAttention ? "destructive" : cancelling ? "warning" : "success"}>
              {needsAttention ? "Payment failed" : cancelling ? "Cancelled" : "Active"}
            </Badge>
          )}
        </div>
        <CardDescription>
          {isPro
            ? `Unlimited invoices and ${proExtractionsLive}.`
            : `${FREE_INVOICES_PER_MONTH} invoices and ${FREE_EXTRACTIONS_PER_MONTH} AI extractions a month.`}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {isPro ? (
          <>
            <div className="space-y-3 text-sm">
              {needsAttention && (
                <div className="flex items-start gap-2 rounded-lg bg-destructive/10 p-3 text-destructive" role="alert">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>We couldn&apos;t charge your card. Update it to keep Pro.</span>
                </div>
              )}
              {renewing && subscription.next_charge_date && (
                <div className="flex items-center gap-2">
                  <Calendar className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                  <span className="text-muted-foreground">Next charge:</span>
                  <span className="font-medium">
                    {formatPlanDate(subscription.next_charge_date)} ({PRO_PRICE_NGN_LABEL})
                  </span>
                </div>
              )}
              {!renewing && (
                <div className="flex items-center gap-2">
                  <Calendar className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                  <span className="font-medium">
                    {periodEnd ? `Pro until ${periodEnd}` : "Pro, no end date"}
                  </span>
                </div>
              )}
              {cancelling && (
                <p className="text-muted-foreground">
                  Your subscription won&apos;t renew. You&apos;ll go back to the Free plan after this date.
                </p>
              )}
            </div>

            {managedByPaystack && (
              <div className="flex flex-col gap-2 sm:flex-row">
                <Button
                  variant={needsAttention ? "default" : "outline"}
                  onClick={handleUpdateCard}
                  disabled={updateCardLink.isPending}
                >
                  {updateCardLink.isPending ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <CreditCard className="mr-2 h-4 w-4" aria-hidden="true" />
                  )}
                  Update card
                </Button>
                <Button
                  variant="outline"
                  onClick={() => setConfirmingCancel(true)}
                  disabled={cancelSubscription.isPending}
                >
                  {cancelSubscription.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />}
                  Cancel subscription
                </Button>
              </div>
            )}

            <ConfirmDialog
              open={confirmingCancel}
              onClose={() => setConfirmingCancel(false)}
              onConfirm={handleCancel}
              title="Cancel your subscription?"
              description={
                periodEnd
                  ? `You keep Pro until ${periodEnd}. After that you go back to the Free plan and your card isn't charged again.`
                  : "You keep Pro until the end of the period you've paid for. After that you go back to the Free plan and your card isn't charged again."
              }
              confirmText="Cancel subscription"
              cancelText="Keep Pro"
              variant="destructive"
            />
          </>
        ) : (
          <>
            {usage && (
              <div className="space-y-4">
                <div>
                  <h4 className="text-sm font-semibold">This month</h4>
                  <p className="text-xs text-muted-foreground">Resets on {formatResetDate(usage.resets_at)}</p>
                </div>
                <UsageRow label="Invoices" counter={usage.invoices} />
                <UsageRow label="AI extractions" counter={usage.extractions} />
              </div>
            )}

            {lapsedOpenSubscription ? (
              <div className="space-y-3 rounded-lg bg-accent p-4">
                <h4 className="font-semibold">Your card needs updating</h4>
                <p className="text-sm text-muted-foreground">
                  {needsAttention
                    ? "We couldn't charge your card, so your Pro plan has paused. Update your card and the next charge brings Pro back."
                    : "Your Pro subscription is still set up with Paystack but Pro isn't showing yet. Update your card to get it going again, or contact us if it doesn't clear up."}
                </p>
                {paymentsEnabled ? (
                  <Button onClick={handleUpdateCard} disabled={updateCardLink.isPending} className="w-full">
                    {updateCardLink.isPending ? (
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <CreditCard className="mr-2 h-4 w-4" aria-hidden="true" />
                    )}
                    Update card
                  </Button>
                ) : (
                  <Button asChild className="w-full">
                    <Link href="/contact">
                      <Mail className="mr-2 h-4 w-4" aria-hidden="true" />
                      Contact us
                    </Link>
                  </Button>
                )}
              </div>
            ) : (
              <div className="rounded-lg bg-accent p-4">
                <h4 className="mb-2 font-semibold">Upgrade to Pro</h4>
                <p className="text-sm text-muted-foreground">
                  Unlimited invoices and {proExtractions}.
                </p>
                <p className="mb-3 mt-1 text-sm font-medium tabular-nums">{PRO_PRICE_NGN_LABEL}</p>
                {paymentsEnabled ? (
                  <Button onClick={onUpgrade} className="w-full">
                    <Crown className="mr-2 h-4 w-4" aria-hidden="true" />
                    Upgrade to Pro
                  </Button>
                ) : (
                  <>
                    <p className="mb-3 text-sm">
                      Online payment isn&apos;t available yet. Contact us and we&apos;ll upgrade your account.
                    </p>
                    <Button asChild className="w-full">
                      <Link href="/contact">
                        <Mail className="mr-2 h-4 w-4" aria-hidden="true" />
                        Contact us to upgrade
                      </Link>
                    </Button>
                  </>
                )}
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
