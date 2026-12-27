"use client";

import Link from "next/link";
import { AlertCircle, FileText, Package, Receipt, Users, Wallet, type LucideIcon } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatCurrency } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { DashboardStats } from "@/lib/hooks/use-dashboard";

interface StatsCardsProps {
  stats: DashboardStats;
  isLoading?: boolean;
}

interface Kpi {
  label: string;
  value: React.ReactNode;
  hint: React.ReactNode;
  href: string;
  icon: LucideIcon;
  /** danger: a red number (overdue). */
  tone?: "default" | "danger";
  /** v1.4 solid cards: revenue on accent, expenses on danger. */
  fill?: "accent" | "danger";
  featured?: boolean;
}

/** Long amounts step down a size instead of running out of the card. */
function valueSize(value: React.ReactNode) {
  const length = typeof value === "string" ? value.length : String(value).length;
  if (length > 16) return "text-[22px] leading-7";
  if (length > 12) return "text-h2";
  return "text-h1";
}

function KpiCard({ label, value, hint, href, icon: Icon, tone = "default", fill, featured }: Kpi) {
  return (
    <Link
      href={href}
      className={cn(
        "group min-w-0 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2",
        featured && "col-span-2 lg:col-span-1",
      )}
    >
      <Card
        className={cn(
          "h-full min-w-0 gap-2 p-5 transition-colors",
          fill === "accent" && "border-accent-solid bg-accent-solid text-on-accent group-hover:bg-accent-pressed",
          fill === "danger" && "border-danger bg-danger text-on-danger group-hover:bg-danger-pressed",
          !fill && "group-hover:border-line-strong",
        )}
      >
        <div className="flex items-center justify-between gap-2">
          <p className={cn("text-small", fill ? "font-semibold" : "text-fg-muted")}>{label}</p>
          <Icon
            className={cn(
              "size-5 shrink-0",
              fill ? undefined : tone === "danger" ? "text-danger" : "text-fg-muted",
            )}
            aria-hidden="true"
          />
        </div>
        <p
          className={cn(
            "font-money font-bold tracking-[-0.01em] whitespace-nowrap tabular-nums",
            valueSize(value),
            tone === "danger" && !fill && "text-danger-fg",
          )}
        >
          {value}
        </p>
        <p className={cn("text-small", !fill && "text-fg-muted")}>{hint}</p>
      </Card>
    </Link>
  );
}

export function StatsCards({ stats, isLoading }: StatsCardsProps) {
  if (isLoading) {
    return (
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3" aria-busy="true">
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className={cn("h-[124px] rounded-lg", i === 0 && "col-span-2 lg:col-span-1")} />
        ))}
      </div>
    );
  }

  const money = (amount: number | undefined) => formatCurrency(amount ?? 0, stats.currency);

  const kpis: Kpi[] = [
    {
      label: "Revenue",
      value: money(stats.totalRevenue),
      hint: `From paid invoices · ${money(stats.owedAmount)} owed to you`,
      href: "/dashboard/invoices",
      icon: Wallet,
      fill: "accent",
      featured: true,
    },
    {
      label: "Invoices",
      value: stats.totalInvoices,
      hint: `${stats.paidInvoices} paid · ${stats.unpaidInvoices} unpaid`,
      href: "/dashboard/invoices",
      icon: FileText,
    },
    {
      label: "Overdue",
      value: stats.overdueInvoices,
      hint: stats.overdueInvoices ? "Past their due date" : "Nothing overdue",
      href: "/dashboard/invoices",
      icon: AlertCircle,
      tone: stats.overdueInvoices ? "danger" : "default",
    },
    {
      label: "Clients",
      value: stats.totalClients,
      hint: "Active clients",
      href: "/dashboard/clients",
      icon: Users,
    },
    {
      label: "Products",
      value: stats.totalProducts ?? 0,
      hint: stats.totalInventoryValue ? `${money(stats.totalInventoryValue)} in stock` : "No stock value yet",
      href: "/dashboard/products",
      icon: Package,
    },
    {
      label: "Expenses this month",
      value: money(stats.monthlyExpenses),
      hint: `${stats.monthlyExpenseCount ?? 0} recorded`,
      href: "/dashboard/expenses",
      icon: Receipt,
      fill: "danger",
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
      {kpis.map((kpi) => (
        <KpiCard key={kpi.label} {...kpi} />
      ))}
    </div>
  );
}
