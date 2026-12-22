import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { payoutsApi } from "@/services/api/payouts";
import type { PayoutStatus } from "@/types/payouts";
import { INVOICE_KEYS } from "./useInvoices";

export const PAYOUT_KEYS = {
  status: ["payouts"] as const,
  banks: ["payout-banks"] as const,
  notices: ["payment-notices"] as const,
};

export function usePayouts() {
  return useQuery({
    queryKey: PAYOUT_KEYS.status,
    queryFn: payoutsApi.get,
    staleTime: 60 * 1000,
  });
}

export function useBanks(enabled: boolean) {
  return useQuery({
    queryKey: PAYOUT_KEYS.banks,
    queryFn: payoutsApi.banks,
    enabled,
    staleTime: 24 * 60 * 60 * 1000,
  });
}

/** Paystack's name for a bank + account number, or null when its lookup isn't working and the user
 * must type the name. Runs once the number has all 10 digits. */
export function useResolveAccount(bankCode: string, accountNumber: string) {
  return useQuery({
    queryKey: ["payout-resolve", bankCode, accountNumber],
    queryFn: () => payoutsApi.resolve(bankCode, accountNumber),
    enabled: Boolean(bankCode) && /^\d{10}$/.test(accountNumber),
    gcTime: 0, // don't keep account numbers around as cache keys
    retry: false,
  });
}

function usePayoutChange<T>(mutationFn: (input: T) => Promise<PayoutStatus>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    retry: false,
    onSuccess: (status) => {
      queryClient.setQueryData(PAYOUT_KEYS.status, status);
      // Pay links appear on (or leave) every unpaid invoice.
      queryClient.invalidateQueries({ queryKey: INVOICE_KEYS.all });
    },
  });
}

export const useConnectPayouts = () => usePayoutChange(payoutsApi.connect);
export const useDisconnectPayouts = () =>
  usePayoutChange<void>(() => payoutsApi.disconnect());

/** Online payments the user hasn't dismissed yet. */
export function usePaymentNotices() {
  return useQuery({
    queryKey: PAYOUT_KEYS.notices,
    queryFn: payoutsApi.notices,
    staleTime: 30 * 1000,
  });
}

export function useDismissPaymentNotices() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: payoutsApi.noticesSeen,
    onMutate: () => {
      queryClient.setQueryData(PAYOUT_KEYS.notices, []);
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: PAYOUT_KEYS.notices }),
  });
}
