"use client";

import { useState } from "react";
import Link from "next/link";
import { isAxiosError } from "axios";
import { AlertTriangle, Check, CheckCircle2, ChevronsUpDown, Clock, Landmark, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Skeleton } from "@/components/ui/skeleton";
import { BILLING_HREF } from "@/constants/plans";
import { formatErrorMessage } from "@/lib/utils";
import { cn } from "@/lib/utils";
import {
  useBanks,
  useConnectPayouts,
  useDisconnectPayouts,
  usePayouts,
  useResolveAccount,
} from "@/lib/hooks/use-payouts";
import type { Bank, PayoutStatus } from "@/types/api";

function errorText(error: unknown, fallback: string): string {
  if (!isAxiosError(error)) return fallback;
  if (error.response?.status === 429) return "Too many tries. Wait a minute, then try again.";
  return formatErrorMessage(error.response?.data?.detail, fallback);
}

function Fees({ status }: { status: PayoutStatus }) {
  const free = Number(status.fee_percent) === 0;
  return (
    <div className="space-y-2 rounded-md bg-surface-sunken p-4 text-sm">
      <h3 className="font-semibold text-fg">What each payment costs you</h3>
      <ul className="list-disc space-y-1 pl-5 text-fg-muted">
        <li>
          {free
            ? "InvoyQ fee: none on Pro."
            : `InvoyQ fee: ${status.fee_percent}%, never more than ₦${Number(status.fee_cap).toLocaleString("en-NG")} per payment.`}
        </li>
        <li>{status.paystack_fee_text}</li>
      </ul>
      <p className="text-fg-muted">
        Both are taken from the payment. Paystack sends the rest straight to your bank; InvoyQ never holds your money.
      </p>
      {status.pro_removes_fee && (
        <p>
          <Link href={BILLING_HREF} className="font-semibold text-accent-fg underline-offset-4 hover:underline">
            Go Pro to remove the InvoyQ fee
          </Link>
        </p>
      )}
    </div>
  );
}

function BankPicker({ banks, value, onChange }: { banks: Bank[]; value: string; onChange: (code: string) => void }) {
  const [open, setOpen] = useState(false);
  const selected = banks.find((b) => b.code === value);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          id="payout-bank"
          type="button"
          variant="outline"
          role="combobox"
          aria-expanded={open}
          className={cn("w-full justify-between font-normal", !selected && "text-fg-muted")}
        >
          <span className="truncate">{selected?.name ?? "Choose your bank"}</span>
          <ChevronsUpDown className="size-4 shrink-0 text-fg-subtle" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[var(--radix-popover-trigger-width)] p-0">
        <Command>
          <CommandInput placeholder="Search banks..." />
          <CommandList>
            <CommandEmpty>No bank found.</CommandEmpty>
            <CommandGroup>
              {banks.map((bank) => (
                <CommandItem
                  key={bank.code}
                  value={`${bank.name} ${bank.code}`}
                  onSelect={() => {
                    onChange(bank.code);
                    setOpen(false);
                  }}
                >
                  <Check className={cn("size-4", bank.code === value ? "opacity-100" : "opacity-0")} />
                  <span className="truncate">{bank.name}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

function ConnectForm({ onDone, onCancel }: { onDone: () => void; onCancel?: () => void }) {
  const banks = useBanks(true);
  const connect = useConnectPayouts();
  const [bankCode, setBankCode] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  // The name the box was ticked for: another account un-ticks it by itself.
  const [confirmedName, setConfirmedName] = useState<string | null>(null);
  const resolved = useResolveAccount(bankCode, accountNumber);
  // null: Paystack's lookup isn't working, so the name is typed and checked by a person
  const lookupDown = resolved.data === null && !resolved.isFetching;
  const [typedName, setTypedName] = useState("");
  const name = lookupDown ? typedName.trim() : resolved.data;
  const confirmed = Boolean(name) && confirmedName === `${bankCode}:${accountNumber}:${name}`;

  if (banks.isLoading) return <Skeleton className="h-40 w-full rounded-md" />;
  if (banks.isError || !banks.data) {
    return (
      <Alert variant="destructive">
        <AlertDescription className="flex flex-wrap items-center gap-3">
          The bank list didn&apos;t load.
          <Button size="sm" variant="outline" onClick={() => banks.refetch()}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!name || !confirmed) return;
    connect.mutate(
      { bank_code: bankCode, account_number: accountNumber, account_name: name },
      {
        onSuccess: ({ data }) => {
          toast.success(data.request ? "Details sent. We'll take it from here." : "You're set to get paid.");
          onDone();
        },
        onError: (error) => {
          toast.error(errorText(error, "Your details couldn't be sent. Please try again."));
          if (isAxiosError(error) && error.response?.status === 409) void resolved.refetch(); // the name is different now
        },
      },
    );
  };

  return (
    <form onSubmit={submit} className="space-y-5">
      <div className="space-y-2">
        <Label htmlFor="payout-bank">Bank</Label>
        <BankPicker banks={banks.data} value={bankCode} onChange={setBankCode} />
      </div>
      <div className="space-y-2">
        <Label htmlFor="payout-number">Account number</Label>
        <Input
          id="payout-number"
          inputMode="numeric"
          autoComplete="off"
          maxLength={10}
          placeholder="10 digits"
          value={accountNumber}
          onChange={(e) => setAccountNumber(e.target.value.replace(/\D/g, "").slice(0, 10))}
          aria-describedby="payout-result"
        />
      </div>

      <div id="payout-result" aria-live="polite" className="space-y-4">
        {resolved.isFetching && (
          <p className="flex items-center gap-2 text-sm text-fg-muted">
            <Loader2 className="size-4 animate-spin" /> Checking the account name...
          </p>
        )}
        {resolved.isError && !resolved.isFetching && (
          <p className="text-sm text-danger-fg">{errorText(resolved.error, "We couldn't check that account. Please try again.")}</p>
        )}
        {lookupDown && (
          <div className="space-y-2">
            <Label htmlFor="payout-name">Account name</Label>
            <Input
              id="payout-name"
              autoComplete="off"
              maxLength={200}
              value={typedName}
              onChange={(e) => setTypedName(e.target.value)}
              aria-describedby="payout-name-help"
            />
            <p id="payout-name-help" className="text-sm text-fg-muted">
              We couldn&apos;t look the name up just now. Type it exactly as your bank has it.
            </p>
          </div>
        )}
        {name && !resolved.isFetching && (
          <>
            {!lookupDown && (
              <div className="rounded-md border border-accent-solid bg-accent-soft p-4">
                <p className="text-sm text-fg-muted">Account name</p>
                <p className="text-xl font-bold break-words text-fg">{name}</p>
              </div>
            )}
            <Alert variant="warning">
              <AlertTriangle />
              <AlertDescription>
                Check these details carefully. Money sent to a wrong account can&apos;t be recovered by Paystack or InvoyQ.
              </AlertDescription>
            </Alert>
            <div className="flex items-center gap-3">
              <Checkbox
                id="payout-confirm"
                checked={confirmed}
                onCheckedChange={(on) => setConfirmedName(on ? `${bankCode}:${accountNumber}:${name}` : null)}
              />
              <Label htmlFor="payout-confirm">Yes, this is my account</Label>
            </div>
          </>
        )}
      </div>

      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!confirmed || connect.isPending}>
          {connect.isPending && <Loader2 className="animate-spin" />}
          Send details
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}

/** Details we already have: waiting for approval, or sent back with a reason. */
function RequestNotice({ status }: { status: PayoutStatus }) {
  const { request, account } = status;
  if ((request?.status ?? status.status) === "needs_fixing") {
    return (
      <Alert variant="warning">
        <AlertTriangle />
        <AlertDescription>
          <p className="font-semibold">Your bank details need fixing</p>
          <p>{status.reason}</p>
          {account && <p>Payments keep going to your current account.</p>}
        </AlertDescription>
      </Alert>
    );
  }
  if (!request) return null;
  return (
    <div className="flex items-start gap-3 rounded-md border border-line bg-surface-sunken p-4">
      <Clock className="size-5 shrink-0 text-fg-muted" aria-hidden="true" />
      <div className="min-w-0 space-y-1 text-sm">
        <p className="font-semibold text-fg">
          {account
            ? "We're checking your new account. Payments go to your current one until it's ready."
            : "We're setting up your payouts. This usually takes one business day."}
        </p>
        <p className="break-words text-fg-muted">
          {request.account_name}, {request.bank_name}, account ending {request.account_last4}
        </p>
      </div>
    </div>
  );
}

/** Settings › Get paid: the bank account that invoice payments settle to. */
export function GetPaidForm() {
  const payouts = usePayouts();
  const disconnect = useDisconnectPayouts();
  const [changing, setChanging] = useState(false);
  const [confirmingDisconnect, setConfirmingDisconnect] = useState(false);

  if (payouts.isLoading) return <Skeleton className="h-48 w-full rounded-md" />;
  if (payouts.isError || !payouts.data) {
    return (
      <Alert variant="destructive">
        <AlertDescription className="flex flex-wrap items-center gap-3">
          Your payout details didn&apos;t load.
          <Button size="sm" variant="outline" onClick={() => payouts.refetch()}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  const status = payouts.data;
  if (!status.available) return <p className="text-sm text-fg-muted">Online payments aren&apos;t available yet.</p>;

  const { account } = status;
  const editing = changing || (!account && status.status !== "pending");
  return (
    <div className="space-y-6">
      <RequestNotice status={status} />
      {editing ? (
        <ConnectForm onDone={() => setChanging(false)} onCancel={changing ? () => setChanging(false) : undefined} />
      ) : !account ? (
        <Button variant="outline" onClick={() => setChanging(true)}>
          Change details
        </Button>
      ) : (
        <>
          <div className="flex items-start gap-4 rounded-md border border-line p-4">
            <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-success-soft text-success-fg">
              <Landmark className="size-5" aria-hidden="true" />
            </div>
            <div className="min-w-0 space-y-1">
              <p className="font-semibold break-words text-fg">{account.account_name}</p>
              <p className="text-sm text-fg-muted">
                {account.bank_name}, account ending {account.account_last4}
              </p>
              <p className="flex items-center gap-1.5 text-sm text-success-fg">
                <CheckCircle2 className="size-4" aria-hidden="true" /> Unpaid naira invoices have a pay link
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-3">
            <Button variant="outline" onClick={() => setChanging(true)}>
              Change account
            </Button>
            <Button variant="ghost" className="text-danger-fg" onClick={() => setConfirmingDisconnect(true)}>
              Disconnect
            </Button>
          </div>
        </>
      )}

      <Fees status={status} />

      <ConfirmDialog
        open={confirmingDisconnect}
        onClose={() => setConfirmingDisconnect(false)}
        onConfirm={() =>
          disconnect.mutate(undefined, {
            onSuccess: () => toast.success("Disconnected. Pay links no longer take payments."),
            onError: (error) => toast.error(errorText(error, "Couldn't disconnect. Please try again.")),
          })
        }
        title="Disconnect your account?"
        description="Clients won't be able to pay from links you've already shared. To start again, you'll send your bank details for a new check."
        confirmText="Disconnect"
        cancelText="Keep it"
        variant="destructive"
      />
    </div>
  );
}
