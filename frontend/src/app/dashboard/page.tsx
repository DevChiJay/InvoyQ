"use client";

import Link from "next/link";
import { AlertCircle, Plus, Sparkles } from "lucide-react";
import { useAuthStore } from "@/stores/auth-store";
import { useDashboardStats, useRecentInvoices } from "@/lib/hooks/use-dashboard";
import { StatsCards } from "@/components/dashboard/stats-cards";
import { RecentInvoices } from "@/components/dashboard/recent-invoices";
import { PaymentNotices } from "@/components/dashboard/payment-notices";
import { PageHeader } from "@/components/shared/page-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DEFAULT_CURRENCY } from "@/lib/currency";

const EMPTY_STATS = {
  totalClients: 0,
  totalInvoices: 0,
  totalRevenue: 0,
  owedAmount: 0,
  overdueInvoices: 0,
  paidInvoices: 0,
  unpaidInvoices: 0,
  currency: DEFAULT_CURRENCY,
};

export default function DashboardPage() {
  const { user } = useAuthStore();
  const stats = useDashboardStats();
  const recent = useRecentInvoices(5);
  const firstName = user?.full_name?.split(" ")[0];

  return (
    <div className="space-y-6">
      <PageHeader
        title={firstName ? `Welcome back, ${firstName}` : "Dashboard"}
        description="Here's where your invoicing stands."
        actions={
          <Button variant="outline" asChild>
            <Link href="/dashboard/invoices/new">
              <Plus className="h-4 w-4" />
              New invoice
            </Link>
          </Button>
        }
      />

      <PaymentNotices />

      <Card className="flex-row flex-wrap items-center gap-4 border-ai-line bg-ai-soft px-6 py-5 shadow-none">
        <div className="flex size-12 shrink-0 items-center justify-center rounded-full bg-accent-solid text-on-accent">
          <Sparkles className="size-5" aria-hidden="true" />
        </div>
        <div className="flex min-w-0 flex-[1_1_320px] flex-col gap-1">
          <h2 className="text-h3 font-bold">Turn a chat into an invoice</h2>
          <p className="text-small text-fg-muted">
            Paste a WhatsApp or email conversation. The AI drafts the invoice and you check it before saving.
          </p>
        </div>
        <Button asChild className="w-full sm:w-auto">
          <Link href="/dashboard/extract">Extract from chat</Link>
        </Button>
      </Card>

      {(stats.isError || recent.isError) && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Some numbers didn&apos;t load</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            <span>Check your connection, then try again.</span>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                stats.refetch();
                recent.refetch();
              }}
            >
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <StatsCards stats={stats.data ?? EMPTY_STATS} isLoading={stats.isLoading} />

      <RecentInvoices invoices={recent.data ?? []} isLoading={recent.isLoading} />
    </div>
  );
}
