"use client";

import { useState } from "react";
import { isAxiosError } from "axios";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Landmark, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { adminAPI } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { formatErrorMessage } from "@/lib/utils";
import type { AdminPayout, PayoutApprovalError, PayoutBankDetails, PayoutState } from "@/types/api";

const KEY = ["admin", "payouts"] as const;

const STATUS: Record<PayoutState, { label: string; variant: "success" | "warning" | "danger" | "muted" }> = {
  active: { label: "Active", variant: "success" },
  pending: { label: "Pending", variant: "warning" },
  needs_fixing: { label: "Needs fixing", variant: "danger" },
  not_set_up: { label: "Off", variant: "muted" },
};

type Action = { kind: "approve" | "fix" | "off"; payout: AdminPayout };

function Details({ title, details }: { title: string; details: PayoutBankDetails }) {
  return (
    <div className="min-w-0 rounded-md bg-surface-sunken p-3 text-sm">
      <p className="font-semibold text-fg">{title}</p>
      <p className="break-words">{details.bank_name || "Bank not given"}</p>
      <p className="tabular-nums select-all">{details.account_number || "Account number not given"}</p>
      <p className="break-words">{details.account_name || "Name not given"}</p>
    </div>
  );
}

function ActionDialog({ action, mode, onClose }: { action: Action; mode: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { kind, payout } = action;
  const [text, setText] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [refused, setRefused] = useState<PayoutApprovalError | null>(null);
  const needsConfirmation = refused?.code === "needs_confirmation";

  const run = useMutation({
    mutationFn: async () => {
      const value = text.trim();
      if (kind === "off") return adminAPI.switchOffPayout(payout.user_id, value || undefined);
      const id = payout.request?.id ?? "";
      if (kind === "fix") return adminAPI.markPayoutNeedsFixing(payout.user_id, id, value);
      return adminAPI.approvePayout(payout.user_id, {
        request_id: id,
        subaccount_code: value,
        confirmed: needsConfirmation && confirmed,
      });
    },
    onSuccess: () => {
      toast.success(kind === "approve" ? "Payouts are active" : kind === "fix" ? "Marked as needing fixing" : "Payouts switched off");
      void queryClient.invalidateQueries({ queryKey: KEY });
      onClose();
    },
    onError: (error) => {
      const data = isAxiosError(error) ? error.response?.data : undefined;
      setConfirmed(false);
      setRefused({
        code: data?.code ?? "refused",
        detail: formatErrorMessage(data?.detail, "That didn't work. Please try again."),
        details: data?.details ?? null,
      });
    },
  });

  const copy = {
    approve: {
      title: "Attach a subaccount",
      description: `Create a new subaccount in Paystack (${mode} mode) with these details, then paste its code. We check it with Paystack before it goes live.`,
      label: "Subaccount code",
      placeholder: "ACCT_...",
      button: needsConfirmation ? "Activate without Paystack's check" : "Check and activate",
    },
    fix: {
      title: "Needs fixing",
      description: "The user sees this reason in Settings and can send new details. It isn't emailed.",
      label: "Reason",
      placeholder: "The account name doesn't match your business",
      button: "Save reason",
    },
    off: {
      title: "Switch payouts off",
      description: "Pay links stop taking payments straight away. A checkout a client already has open can still be paid.",
      label: "Reason the user will see (optional)",
      placeholder: "",
      button: "Switch off",
    },
  }[kind];
  const ready = (kind === "off" || text.trim().length >= 3) && (!needsConfirmation || confirmed);

  return (
    <Dialog open onOpenChange={(open) => !open && !run.isPending && onClose()}>
      <DialogContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (ready) run.mutate();
          }}
        >
          <DialogHeader>
            <DialogTitle>{copy.title}</DialogTitle>
            <DialogDescription>
              {payout.business_name ?? payout.email}. {copy.description}
            </DialogDescription>
          </DialogHeader>
          {kind === "approve" && payout.request && !refused?.details && (
            <Details title="Submitted by the user" details={payout.request} />
          )}
          <div className="space-y-2">
            <Label htmlFor="payout-action-text">{copy.label}</Label>
            <Input
              id="payout-action-text"
              autoComplete="off"
              maxLength={kind === "approve" ? 64 : 200}
              placeholder={copy.placeholder}
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                if (kind === "approve") setRefused(null); // another code needs its own check
              }}
            />
          </div>
          {refused && (
            <Alert variant={needsConfirmation ? "warning" : "destructive"}>
              <AlertDescription>
                {refused.detail}
                {refused.details?.problem && <span className="block">{refused.details.problem}</span>}
              </AlertDescription>
            </Alert>
          )}
          {refused?.details && (
            <div className="grid gap-3 sm:grid-cols-2">
              <Details title="Submitted by the user" details={refused.details.submitted} />
              <Details title="In Paystack" details={refused.details.paystack} />
            </div>
          )}
          {needsConfirmation && (
            <div className="flex items-start gap-3">
              <Checkbox id="payout-hand-check" checked={confirmed} onCheckedChange={(on) => setConfirmed(on === true)} />
              <Label htmlFor="payout-hand-check" className="leading-5">
                I compared the bank and account number in the Paystack dashboard, in {mode} mode, and they match
              </Label>
            </div>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={run.isPending}>
              Cancel
            </Button>
            <Button type="submit" variant={kind === "off" ? "destructive" : "default"} disabled={!ready || run.isPending}>
              {run.isPending && <Loader2 className="animate-spin" />}
              {copy.button}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function PayoutRow({ payout, onAction }: { payout: AdminPayout; onAction: (action: Action) => void }) {
  const { request, account } = payout;
  const status = STATUS[payout.status];
  return (
    <Card className="gap-4 px-6 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-h3 break-words">{payout.business_name ?? "Deleted user"}</h2>
          <p className="text-sm break-words text-fg-muted">{payout.email}</p>
        </div>
        <Badge variant={status.variant}>{status.label}</Badge>
      </div>

      {account && (
        <p className="text-sm text-fg-muted">
          {account.active ? "In use" : "Not in use"}: {account.bank_name}, account ending {account.account_last4},{" "}
          {account.account_name}. <code className="select-all">{account.subaccount_code}</code> ({account.mode}
          {account.checked_with_paystack === false && ", confirmed by hand"}), approved {formatDate(account.approved_at)}
        </p>
      )}
      {payout.off_reason && <p className="text-sm text-fg-muted">Switched off: {payout.off_reason}</p>}

      {request && (
        <div className="space-y-2">
          <Details
            title={`${account?.active ? "Bank change" : "New details"}, sent ${formatDate(request.submitted_at)}`}
            details={request}
          />
          {!request.name_checked && (
            <p className="text-sm text-warning-fg">
              The user typed this account name. Paystack&apos;s name lookup wasn&apos;t working, so it isn&apos;t checked.
            </p>
          )}
          {request.status === "needs_fixing" && (
            <p className="text-sm text-danger-fg">Waiting for the user to fix: {request.reason}</p>
          )}
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        {request && <Button onClick={() => onAction({ kind: "approve", payout })}>Attach code</Button>}
        {request && (
          <Button variant="outline" onClick={() => onAction({ kind: "fix", payout })}>
            Needs fixing
          </Button>
        )}
        {account?.active && (
          <Button variant="ghost" className="text-danger-fg" onClick={() => onAction({ kind: "off", payout })}>
            Switch off
          </Button>
        )}
      </div>
    </Card>
  );
}

export default function AdminPayoutsPage() {
  const [action, setAction] = useState<Action | null>(null);
  const payouts = useQuery({
    queryKey: KEY,
    queryFn: async () => (await adminAPI.getPayouts()).data,
    gcTime: 0, // full account numbers: don't keep them after leaving the page
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 font-display text-2xl font-semibold tracking-tight sm:text-3xl">
          <Landmark className="h-7 w-7 text-primary" aria-hidden="true" />
          Payouts
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Bank details waiting for a Paystack subaccount come first.
          {payouts.data && ` Paystack is in ${payouts.data.mode} mode.`}
        </p>
      </div>
      {payouts.isLoading ? (
        <Skeleton className="h-40 w-full rounded-md" />
      ) : payouts.isError || !payouts.data ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            Payouts didn&apos;t load.
            <Button size="sm" variant="outline" onClick={() => payouts.refetch()}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : payouts.data.items.length === 0 ? (
        <p className="text-sm text-fg-muted">Nobody has sent bank details yet.</p>
      ) : (
        payouts.data.items.map((payout) => <PayoutRow key={payout.user_id} payout={payout} onAction={setAction} />)
      )}
      {action && payouts.data && <ActionDialog action={action} mode={payouts.data.mode} onClose={() => setAction(null)} />}
    </div>
  );
}
