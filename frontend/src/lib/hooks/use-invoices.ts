import {
  useQuery,
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { invoicesAPI } from "@/lib/api";
import type {
  Invoice,
  InvoiceAction,
  InvoiceCreate,
  InvoiceUpdate,
  InvoiceListParams,
} from "@/types/api";
import { toast } from "sonner";
import { formatErrorMessage } from "@/lib/utils";
import { parseLimitError } from "@/lib/plan";
import { BILLING_HREF } from "@/constants/plans";
import { USAGE_QUERY_KEY } from "@/lib/hooks/use-usage";

const PAGE_SIZE = 50;

export const useInvoices = (params?: InvoiceListParams) => {
  return useQuery({
    queryKey: ["invoices", params],
    queryFn: async () => {
      const response = await invoicesAPI.getAll(params);
      return response.data;
    },
  });
};

export const useInfiniteInvoices = (
  params?: Omit<InvoiceListParams, "skip" | "limit">,
) => {
  return useInfiniteQuery({
    queryKey: ["invoices", "infinite", params],
    queryFn: async ({ pageParam = 0 }) => {
      const response = await invoicesAPI.getAll({
        ...params,
        limit: PAGE_SIZE,
        skip: pageParam as number,
      });
      return response.data;
    },
    getNextPageParam: (lastPage) =>
      lastPage.has_more ? lastPage.offset + lastPage.items.length : undefined,
    initialPageParam: 0,
    staleTime: 2 * 60 * 1000,
  });
};

export const useInvoice = (id: string) => {
  return useQuery({
    queryKey: ["invoices", id],
    queryFn: async () => {
      const response = await invoicesAPI.getById(id);
      return response.data;
    },
    enabled: !!id,
  });
};

export const useCreateInvoice = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: InvoiceCreate) => invoicesAPI.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
      queryClient.invalidateQueries({ queryKey: ["recent-invoices"] });
      queryClient.invalidateQueries({ queryKey: USAGE_QUERY_KEY });
      toast.success("Invoice created successfully");
    },
    onError: (error: unknown) => {
      queryClient.invalidateQueries({ queryKey: USAGE_QUERY_KEY });
      const err = error as { response?: { data?: { detail?: unknown } } };
      const message = formatErrorMessage(
        err.response?.data?.detail,
        "Failed to create invoice",
      );
      if (parseLimitError(error)) {
        toast.error(message, {
          duration: 10_000,
          action: { label: "Upgrade options", onClick: () => window.location.assign(BILLING_HREF) },
        });
        return;
      }
      toast.error(message);
    },
  });
};

export const useUpdateInvoice = (id: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: InvoiceUpdate) => invoicesAPI.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["invoices", id] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
      queryClient.invalidateQueries({ queryKey: ["recent-invoices"] });
      toast.success("Invoice updated successfully");
    },
    onError: (error: unknown) => {
      const err = error as { response?: { data?: { detail?: unknown } } };
      const message = formatErrorMessage(
        err.response?.data?.detail,
        "Failed to update invoice",
      );
      toast.error(message);
    },
  });
};

const STATUS_ACTIONS: Record<InvoiceAction, { done: string; undo: InvoiceAction }> = {
  share: { done: "Marked as Sent", undo: "undo_share" },
  undo_share: { done: "Moved back to Draft. Its pay link is off.", undo: "share" },
  mark_paid: { done: "Marked as Paid", undo: "mark_unpaid" },
  mark_unpaid: { done: "No longer marked as Paid", undo: "mark_paid" },
  cancel: { done: "Invoice cancelled", undo: "reopen" },
  reopen: { done: "Invoice reopened", undo: "cancel" },
};

const refreshInvoices = (queryClient: ReturnType<typeof useQueryClient>) => {
  for (const key of ["invoices", "dashboard-stats", "recent-invoices"]) {
    void queryClient.invalidateQueries({ queryKey: [key] });
  }
};

/** Status changes for one invoice. Each says what happened and offers Undo. */
export const useInvoiceStatus = (id: string) => {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: async (action: InvoiceAction) => (await invoicesAPI.changeStatus(id, action)).data,
    onSuccess: (invoice) => {
      queryClient.setQueryData(["invoices", id], invoice);
      refreshInvoices(queryClient);
    },
  });

  const announce = (action: InvoiceAction, description?: string, offerUndo = true) => {
    const { done, undo } = STATUS_ACTIONS[action];
    toast.success(done, {
      id: `invoice-status-${id}`, // replaces the last one, so an old Undo never lingers
      description,
      duration: offerUndo ? 10_000 : 4_000,
      action: offerUndo ? { label: "Undo", onClick: () => void change(undo, false) } : undefined,
    });
  };

  /** The changed invoice, or null after showing why it couldn't change. */
  const change = async (action: InvoiceAction, offerUndo = true): Promise<Invoice | null> => {
    try {
      const invoice = await mutation.mutateAsync(action);
      announce(action, undefined, offerUndo);
      return invoice;
    } catch (error) {
      const err = error as { response?: { data?: { detail?: unknown } } };
      toast.error(formatErrorMessage(err.response?.data?.detail, "That didn't work. Please try again."));
      refreshInvoices(queryClient); // it may have changed elsewhere
      return null;
    }
  };

  /**
   * Call before an invoice leaves the user's hands (link, WhatsApp, PDF, print). A draft becomes Sent,
   * which turns its pay link on; anything else comes back unchanged.
   */
  const share = async (invoice: Invoice): Promise<Invoice | null> =>
    invoice.status === "draft" ? change("share") : invoice;

  return { change, share, announce, isPending: mutation.isPending };
};

export const useDeleteInvoice = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (id: string) => invoicesAPI.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
      queryClient.invalidateQueries({ queryKey: ["recent-invoices"] });
      toast.success("Invoice deleted successfully");
    },
    onError: (error: unknown) => {
      const err = error as { response?: { data?: { detail?: unknown } } };
      const message = formatErrorMessage(
        err.response?.data?.detail,
        "Failed to delete invoice",
      );
      toast.error(message);
    },
  });
};

export const useSendInvoiceEmail = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, email }: { id: string; email?: string }) =>
      invoicesAPI.sendEmail(id, email),
    // The page shows the result
    onSettled: () => refreshInvoices(queryClient),
  });
};
