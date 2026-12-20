'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, Package, Pencil, Plus, Search, SearchX, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { useProductStore, type StockStatus } from '@/stores/product-store';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { EmptyState } from '@/components/shared/empty-state';
import { Money } from '@/components/shared/money';
import { PageHeader } from '@/components/shared/page-header';
import { SortableHead } from '@/components/shared/sortable-head';

// Same band as the backend's stock_status=low and the app's Products filter.
const LOW_STOCK_MAX = 10;
const isLowStock = (qty: number) => qty > 0 && qty <= LOW_STOCK_MAX;

const STOCK_FILTERS: { value: 'all' | StockStatus; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'in', label: 'In stock' },
  { value: 'low', label: 'Low stock' },
  { value: 'out', label: 'Out of stock' },
];

function StockCell({ qty }: { qty: number }) {
  if (isLowStock(qty)) {
    return (
      <span className="inline-flex items-center justify-end gap-2">
        <Badge variant="warning">
          <AlertTriangle aria-hidden="true" />
          Low stock
        </Badge>
        <span className="money text-warning-fg">{qty}</span>
      </span>
    );
  }
  return <span className={qty <= 0 ? 'money text-danger-fg' : 'money'}>{qty}</span>;
}

export function ProductList() {
  const {
    products,
    total,
    hasMore,
    isLoading,
    error,
    filters,
    fetchProducts,
    deleteProduct,
    setFilters,
    clearError,
  } = useProductStore();

  const [searchInput, setSearchInput] = useState(filters.search || '');
  const [deleteId, setDeleteId] = useState<string | null>(null);

  useEffect(() => {
    fetchProducts();
  }, [fetchProducts]);

  useEffect(() => {
    if (error) {
      toast.error(error);
      clearError();
    }
  }, [error, clearError]);

  // Debounced search
  useEffect(() => {
    const timer = setTimeout(() => {
      if (searchInput !== filters.search) {
        setFilters({ search: searchInput, skip: 0 });
        fetchProducts({ search: searchInput, skip: 0 });
      }
    }, 500);
    return () => clearTimeout(timer);
  }, [searchInput, filters.search, setFilters, fetchProducts]);

  const handleFilterChange = (key: string, value: any) => {
    setFilters({ [key]: value, skip: 0 });
    fetchProducts({ [key]: value, skip: 0 });
  };

  const handleSort = (field: string) => {
    const newOrder = filters.sort_by === field && filters.sort_order === -1 ? 1 : -1;
    setFilters({ sort_by: field as any, sort_order: newOrder });
    fetchProducts({ sort_by: field as any, sort_order: newOrder });
  };

  const handleLoadMore = () => {
    const newSkip = (filters.skip || 0) + (filters.limit || 20);
    fetchProducts({ skip: newSkip });
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteProduct(id);
      toast.success('Product deactivated successfully');
      setDeleteId(null);
    } catch (error) {
      toast.error('Failed to deactivate product');
    }
  };

  const sortDirection = (field: string) =>
    filters.sort_by === field ? (filters.sort_order === -1 ? 'desc' : 'asc') : null;
  const hasActiveFilter =
    Boolean(filters.search) || filters.is_active !== undefined || filters.stock_status !== undefined;
  const initialLoading = isLoading && products.length === 0;

  const statusBadge = (active: boolean) => (
    <Badge variant={active ? 'success' : 'muted'}>{active ? 'Active' : 'Inactive'}</Badge>
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Products"
        description="Manage your product catalog and inventory"
        actions={
          <Button asChild>
            <Link href="/dashboard/products/new">
              <Plus className="h-4 w-4" />
              Add Product
            </Link>
          </Button>
        }
      />

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-0 flex-[1_1_320px]">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            type="search"
            aria-label="Search products"
            placeholder="Search by name, SKU, or description"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            className="pl-10"
          />
        </div>
        <ToggleGroup
          type="single"
          variant="segmented"
          aria-label="Stock filter"
          className="max-w-full overflow-x-auto"
          value={filters.stock_status ?? 'all'}
          onValueChange={(value) => {
            // Radix sends '' when the pressed item is clicked again; keep a selection.
            if (!value) return;
            handleFilterChange('stock_status', value === 'all' ? undefined : value);
          }}
        >
          {STOCK_FILTERS.map((f) => (
            <ToggleGroupItem key={f.value} value={f.value}>
              {f.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <Select
          value={filters.is_active === undefined ? 'all' : filters.is_active ? 'active' : 'inactive'}
          onValueChange={(value) =>
            handleFilterChange('is_active', value === 'all' ? undefined : value === 'active')
          }
        >
          <SelectTrigger className="w-full sm:w-44" aria-label="Filter by active status">
            <SelectValue placeholder="Filter by status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Products</SelectItem>
            <SelectItem value="active">Active Only</SelectItem>
            <SelectItem value="inactive">Inactive Only</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {initialLoading ? (
        <Card className="gap-0 p-4" aria-busy="true">
          <div className="space-y-3">
            {[1, 2, 3, 4, 5].map((i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        </Card>
      ) : products.length === 0 ? (
        <Card>
          {hasActiveFilter ? (
            <EmptyState
              icon={SearchX}
              title="No products match"
              description="Try a different search, stock level or status."
              action={
                <Button
                  variant="outline"
                  onClick={() => {
                    setSearchInput('');
                    setFilters({ is_active: undefined, stock_status: undefined, skip: 0 });
                    fetchProducts({ is_active: undefined, stock_status: undefined, skip: 0 });
                  }}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={Package}
              title="No products yet"
              description="Add the things you sell to pick them straight into invoices and track stock."
              action={
                <Button asChild>
                  <Link href="/dashboard/products/new">Add your first product</Link>
                </Button>
              }
            />
          )}
        </Card>
      ) : (
        <>
          <Card className="hidden gap-0 py-0 md:block">
            <Table className="min-w-[820px]">
              <TableHeader>
                <TableRow>
                  <SortableHead label="SKU" direction={sortDirection('sku')} onSort={() => handleSort('sku')} />
                  <SortableHead label="Name" direction={sortDirection('name')} onSort={() => handleSort('name')} />
                  <SortableHead label="Price" align="right" direction={sortDirection('unit_price')} onSort={() => handleSort('unit_price')} />
                  <SortableHead label="In stock" align="right" direction={sortDirection('quantity_available')} onSort={() => handleSort('quantity_available')} />
                  <TableHead>Status</TableHead>
                  <TableHead className="w-24 text-right">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {products.map((product) => (
                  <TableRow key={product.id}>
                    <TableCell className="text-small whitespace-nowrap text-fg-muted">{product.sku}</TableCell>
                    <TableCell className="text-body">
                      <Link
                        href={`/dashboard/products/${product.id}`}
                        className="rounded-sm hover:underline focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                      >
                        {product.name}
                      </Link>
                    </TableCell>
                    <TableCell className="text-right">
                      <Money amount={product.unit_price} currency={product.currency} className="money" />
                    </TableCell>
                    <TableCell className="text-right">
                      <StockCell qty={product.quantity_available} />
                    </TableCell>
                    <TableCell>{statusBadge(product.is_active)}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="icon-sm" asChild>
                          <Link href={`/dashboard/products/${product.id}`} aria-label={`Edit ${product.name}`}>
                            <Pencil />
                          </Link>
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Deactivate ${product.name}`}
                          onClick={() => setDeleteId(product.id)}
                          disabled={!product.is_active}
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

          <ul className="space-y-2 md:hidden">
            {products.map((product) => (
              <li key={product.id}>
                <Card className="flex-row items-center gap-3 p-4">
                  <Link
                    href={`/dashboard/products/${product.id}`}
                    className="min-w-0 flex-1 rounded-sm focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-body-strong">{product.name}</p>
                      <Money amount={product.unit_price} currency={product.currency} className="money font-semibold" />
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2 text-sm text-muted-foreground">
                      <span className="tabular-nums">
                        {product.sku} · {product.quantity_available} in stock
                      </span>
                      <span className="flex shrink-0 gap-1">
                        {isLowStock(product.quantity_available) && <Badge variant="warning">Low stock</Badge>}
                        {statusBadge(product.is_active)}
                      </span>
                    </div>
                  </Link>
                </Card>
              </li>
            ))}
          </ul>
        </>
      )}

      {hasMore && (
        <div className="flex justify-center">
          <Button variant="outline" onClick={handleLoadMore} disabled={isLoading}>
            {isLoading ? 'Loading...' : 'Load More'}
          </Button>
        </div>
      )}

      {products.length > 0 && (
        <p className="text-center text-sm text-muted-foreground">
          Showing {products.length} of {total} products
        </p>
      )}

      <ConfirmDialog
        open={!!deleteId}
        onClose={() => setDeleteId(null)}
        onConfirm={() => deleteId && handleDelete(deleteId)}
        title="Deactivate Product"
        description="This will mark the product as inactive. You can reactivate it later from the product details page."
        confirmText="Deactivate"
      />
    </div>
  );
}
