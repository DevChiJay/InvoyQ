"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { AlertCircle, FileText, Loader2, Pencil, RefreshCw, Search, SearchX, Sparkles, Trash2 } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { EmptyState } from "@/components/shared/empty-state";
import { Money } from "@/components/shared/money";
import { SortableHead } from "@/components/shared/sortable-head";
import { StatusBadge } from "@/components/shared/status-badge";
import { formatDate, invoiceClientName, invoiceStatus } from "@/lib/format";
import type { Invoice, InvoiceListParams } from "@/types/api";

interface InvoiceListProps {
  invoices: Invoice[];
  isLoading?: boolean;
  onDelete?: (id: string, number: string) => void;
  filters?: InvoiceListParams;
  onFilterChange?: (filters: Partial<InvoiceListParams>) => void;
  hasMore?: boolean;
  isLoadingMore?: boolean;
  onLoadMore?: () => void;
  /** The list failed to load: show the error banner (cached rows, if any, stay below it). */
  isError?: boolean;
  onRetry?: () => void;
  isRetrying?: boolean;
}

const SKELETON_ROWS = [0, 1, 2, 3, 4, 5];

/** Loading placeholder in the table's own shape, so nothing jumps when rows arrive. */
function InvoiceTableSkeleton() {
  return (
    <Card className="gap-0 overflow-hidden py-0" aria-busy="true" aria-label="Loading invoices">
      <div className="hidden h-11 items-center gap-6 bg-surface-sunken px-4 md:flex">
        {["w-16", "w-24", "w-14", "w-14", "w-14"].map((w, i) => (
          <Skeleton key={i} className={`h-3.5 ${w} bg-line`} />
        ))}
        <Skeleton className="ml-auto h-3.5 w-16 bg-line" />
      </div>
      {SKELETON_ROWS.map((i) => (
        <div key={i} className="flex h-16 items-center gap-6 border-t border-line px-4 first:border-t-0 md:first:border-t">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-4 w-32" />
          <Skeleton className="hidden h-4 w-20 md:block" />
          <Skeleton className="hidden h-4 w-20 md:block" />
          <Skeleton className="h-6 w-14 rounded-full" />
          <Skeleton className="ml-auto h-4 w-24" />
        </div>
      ))}
    </Card>
  );
}

const STATUS_FILTERS = [
  { value: "all", label: "All" },
  { value: "draft", label: "Draft" },
  { value: "sent", label: "Sent" },
  { value: "paid", label: "Paid" },
  { value: "overdue", label: "Overdue" },
  { value: "cancelled", label: "Cancelled" },
];

export function InvoiceList({
  invoices,
  isLoading,
  onDelete,
  filters,
  onFilterChange,
  hasMore = false,
  isLoadingMore = false,
  onLoadMore,
  isError = false,
  onRetry,
  isRetrying = false,
}: InvoiceListProps) {
  const [searchInput, setSearchInput] = useState(filters?.search || "");
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  // Infinite scroll sentinel
  useEffect(() => {
    if (!onLoadMore || !hasMore) return;
    const el = sentinelRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting) onLoadMore();
      },
      { threshold: 0.1 },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [onLoadMore, hasMore]);

  // Debounced search — propagates to parent (server-side)
  useEffect(() => {
    const timer = setTimeout(() => {
      if (searchInput !== filters?.search && onFilterChange) {
        onFilterChange({ search: searchInput });
      }
    }, 500);
    return () => clearTimeout(timer);
  }, [searchInput, filters?.search, onFilterChange]);

  const handleSort = (field: InvoiceListParams["sort_by"]) => {
    if (!onFilterChange || !field) return;
    const newOrder =
      filters?.sort_by === field && filters?.sort_order === -1 ? 1 : -1;
    onFilterChange({ sort_by: field, sort_order: newOrder });
  };

  const handleStatusFilter = (status: string) => {
    if (!onFilterChange) return;
    onFilterChange({
      status: status === "all" ? undefined : (status as Invoice["status"]),
    });
  };

  const activeStatus = filters?.status ?? "all";

  const hasActiveFilter = Boolean(filters?.search || filters?.status);
  const sortDirection = (field: InvoiceListParams["sort_by"]) =>
    filters?.sort_by === field ? (filters?.sort_order === -1 ? "desc" : "asc") : null;

  if (!isLoading && !isError && invoices.length === 0 && !hasActiveFilter) {
    return (
      <Card>
        <EmptyState
          icon={FileText}
          title="No invoices yet"
          description="Paste a chat with a client and InvoyQ will draft the invoice, or create one from scratch."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button asChild>
                <Link href="/dashboard/extract">
                  <Sparkles className="h-4 w-4" />
                  Extract from chat
                </Link>
              </Button>
              <Button variant="outline" asChild>
                <Link href="/dashboard/invoices/new">Create manually</Link>
              </Button>
            </div>
          }
        />
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      {/* Filters */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            type="search"
            aria-label="Search invoices"
            placeholder="Search by invoice number or client name"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            className="pl-10"
          />
        </div>
        <ToggleGroup
          type="single"
          variant="segmented"
          value={activeStatus}
          onValueChange={(value) => value && handleStatusFilter(value)}
          aria-label="Filter by status"
          className="flex w-full lg:w-auto"
        >
          {STATUS_FILTERS.map((f) => (
            <ToggleGroupItem key={f.value} value={f.value} className="flex-1 lg:flex-none">
              {f.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      {isError && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-md border border-danger-line bg-danger-soft px-4 py-3"
        >
          <AlertCircle className="size-5 shrink-0 text-danger" aria-hidden="true" />
          <div className="flex min-w-0 flex-[1_1_280px] flex-col gap-1">
            <span className="text-label text-danger-fg">Couldn&apos;t load your invoices.</span>
            <span className="text-small text-fg">Check your connection, then try again. Your invoices are safe.</span>
          </div>
          {onRetry && (
            <Button variant="ghost" className="px-2 text-accent-fg" onClick={onRetry} disabled={isRetrying}>
              <RefreshCw className={isRetrying ? "animate-spin" : undefined} aria-hidden="true" />
              Try again
            </Button>
          )}
        </div>
      )}

      {isLoading ? (
        <InvoiceTableSkeleton />
      ) : isError && invoices.length === 0 ? null : invoices.length === 0 ? (
        <Card>
          <EmptyState
            icon={SearchX}
            title="No invoices match"
            description="Try a different search or status."
            action={
              <Button
                variant="outline"
                onClick={() => {
                  setSearchInput("");
                  onFilterChange?.({ search: "", status: undefined });
                }}
              >
                Clear filters
              </Button>
            }
          />
        </Card>
      ) : (
        <>
          {/* Desktop table */}
          <Card className="hidden gap-0 py-0 md:block">
            <Table className="min-w-[880px]">
              <TableHeader>
                <TableRow>
                  <SortableHead label="Invoice" direction={sortDirection("number")} onSort={() => handleSort("number")} />
                  <TableHead>Client</TableHead>
                  <SortableHead label="Issued" direction={sortDirection("issued_date")} onSort={() => handleSort("issued_date")} />
                  <SortableHead label="Due" direction={sortDirection("due_date")} onSort={() => handleSort("due_date")} />
                  <SortableHead label="Status" direction={sortDirection("status")} onSort={() => handleSort("status")} />
                  <SortableHead label="Amount" align="right" direction={sortDirection("total")} onSort={() => handleSort("total")} />
                  <TableHead className="w-24 text-right">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {invoices.map((invoice) => (
                  <TableRow key={invoice.id}>
                    <TableCell className="text-body-strong whitespace-nowrap">
                      <Link
                        href={`/dashboard/invoices/${invoice.id}`}
                        className="rounded-sm hover:underline focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                      >
                        {invoice.number}
                      </Link>
                    </TableCell>
                    <TableCell className="max-w-56 truncate">{invoiceClientName(invoice)}</TableCell>
                    <TableCell className="whitespace-nowrap text-fg-muted">{formatDate(invoice.issued_date)}</TableCell>
                    <TableCell className="whitespace-nowrap text-fg-muted">{formatDate(invoice.due_date)}</TableCell>
                    <TableCell>
                      <StatusBadge status={invoiceStatus(invoice)} />
                    </TableCell>
                    <TableCell className="text-right">
                      <Money amount={invoice.total} currency={invoice.currency} className="money" />
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="icon-sm" asChild>
                          <Link href={`/dashboard/invoices/${invoice.id}/edit`} aria-label={`Edit ${invoice.number}`}>
                            <Pencil />
                          </Link>
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Delete ${invoice.number}`}
                          onClick={() => onDelete?.(invoice.id, invoice.number ?? "")}
                        >
                          <Trash2 className="text-danger" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>

          {/* Mobile list */}
          <ul className="space-y-2 md:hidden">
            {invoices.map((invoice) => (
              <li key={invoice.id}>
                <Card className="flex-row items-center gap-3 p-4">
                  <Link
                    href={`/dashboard/invoices/${invoice.id}`}
                    className="min-w-0 flex-1 rounded-sm focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-body-strong">{invoice.number}</p>
                      <Money amount={invoice.total} currency={invoice.currency} className="money" />
                    </div>
                    <p className="truncate text-small text-fg-muted">{invoiceClientName(invoice)}</p>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <StatusBadge status={invoiceStatus(invoice)} />
                      <span className="text-caption text-fg-muted">Due {formatDate(invoice.due_date)}</span>
                    </div>
                  </Link>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Delete ${invoice.number}`}
                    onClick={() => onDelete?.(invoice.id, invoice.number ?? "")}
                  >
                    <Trash2 className="text-danger" />
                  </Button>
                </Card>
              </li>
            ))}
          </ul>
        </>
      )}

      {/* Infinite scroll sentinel */}
      <div ref={sentinelRef} className="h-4" />

      {isLoadingMore && (
        <div className="flex justify-center py-4" role="status">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" aria-hidden="true" />
          <span className="sr-only">Loading more invoices</span>
        </div>
      )}
    </div>
  );
}
