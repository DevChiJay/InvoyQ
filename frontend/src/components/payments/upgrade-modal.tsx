"use client";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { CheckCircle2, Crown, Loader2, CreditCard } from "lucide-react";
import { paymentErrorMessage, useStartCheckout } from "@/lib/hooks/use-payments";
import { PRO_PRICE_NGN } from "@/constants/plans";
import { useUsage } from "@/lib/hooks/use-usage";
import { proExtractionsPhrase } from "@/lib/plan";
import { toast } from "sonner";

interface UpgradeModalProps {
  open: boolean;
  onClose: () => void;
}

export function UpgradeModal({ open, onClose }: UpgradeModalProps) {
  const startCheckout = useStartCheckout();
  const { data: usage } = useUsage();
  const extractions = proExtractionsPhrase(usage?.pro_extractions_limit);
  const features = ["Unlimited invoices", extractions.charAt(0).toUpperCase() + extractions.slice(1)];
  // Stay disabled after success: the browser is on its way to Paystack.
  const busy = startCheckout.isPending || startCheckout.isSuccess;

  const handleUpgrade = () => {
    startCheckout.mutate(undefined, {
      onSuccess: (session) => {
        window.location.assign(session.authorization_url);
      },
      onError: (error) => {
        toast.error(paymentErrorMessage(error));
      },
    });
  };

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <div className="flex items-center gap-2">
            <Crown className="h-6 w-6 text-warning" />
            <DialogTitle>Upgrade to Pro</DialogTitle>
          </div>
          <DialogDescription>
            Go beyond the Free plan&apos;s monthly limits on invoices and AI extractions
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          {/* Pricing */}
          <div className="bg-accent p-4 rounded-lg">
            <div className="text-center">
              <div className="text-3xl font-bold">₦{PRO_PRICE_NGN.toLocaleString("en-NG")}</div>
              <div className="text-sm text-muted-foreground">/month</div>
            </div>
          </div>

          {/* Features List */}
          <div>
            <h4 className="text-sm font-semibold mb-3">What you&apos;ll get:</h4>
            <ul className="space-y-2">
              {features.map((feature) => (
                <li key={feature} className="flex items-center gap-2 text-sm">
                  <CheckCircle2 className="h-4 w-4 text-success shrink-0" />
                  <span>{feature}</span>
                </li>
              ))}
            </ul>
          </div>

          {/* Payment method */}
          <div className="flex items-center gap-3 rounded-lg border p-3">
            <CreditCard className="h-4 w-4 shrink-0" />
            <div>
              <div className="text-sm font-medium">Pay with Paystack</div>
              <div className="text-xs text-muted-foreground">
                Renews every month. Cancel any time.
              </div>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose} className="flex-1" disabled={busy}>
              Cancel
            </Button>
            <Button onClick={handleUpgrade} className="flex-1" disabled={busy}>
              {busy ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Taking you to Paystack...
                </>
              ) : (
                <>
                  <Crown className="mr-2 h-4 w-4" />
                  Upgrade Now
                </>
              )}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
