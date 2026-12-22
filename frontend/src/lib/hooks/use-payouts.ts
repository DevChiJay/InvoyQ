import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { payoutsAPI } from "@/lib/api";
import type { PayoutStatus } from "@/types/api";

const PAYOUTS_KEY = ["payouts"] as const;
const NOTICES_KEY = ["payment-notices"] as const;

/** Where the user's payouts stand (not set up, pending, active, needs fixing), and the fees to show. */
export function usePayouts() {
  return useQuery({
    queryKey: PAYOUTS_KEY,
    queryFn: async () => (await payoutsAPI.get()).data,
    staleTime: 60_000,
    retry: 1,
  });
}

export function useBanks(enabled: boolean) {
  return useQuery({
    queryKey: ["payouts", "banks"],
    queryFn: async () => (await payoutsAPI.banks()).data.items,
    enabled,
    staleTime: 24 * 60 * 60 * 1000,
    retry: 1,
  });
}

/** Paystack's name for a bank + account number, or null when its lookup isn't working and the user
 * must type the name. Runs once the number has all 10 digits. */
export function useResolveAccount(bankCode: string, accountNumber: string) {
  return useQuery({
    queryKey: ["payouts", "resolve", bankCode, accountNumber],
    queryFn: async () => (await payoutsAPI.resolve(bankCode, accountNumber)).data.account_name,
    enabled: Boolean(bankCode) && /^\d{10}$/.test(accountNumber),
    staleTime: 5 * 60_000,
    gcTime: 0, // don't keep account numbers around as cache keys
    retry: false,
    refetchOnWindowFocus: false,
  });
}

function usePayoutChange<T>(mutationFn: (input: T) => Promise<{ data: PayoutStatus }>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: ({ data }) => {
      queryClient.setQueryData(PAYOUTS_KEY, data);
      // Pay links appear on (or leave) every unpaid invoice.
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
    },
  });
}

export const useConnectPayouts = () => usePayoutChange(payoutsAPI.connect);
export const useDisconnectPayouts = () => usePayoutChange<void>(() => payoutsAPI.disconnect());

/** Online payments the user hasn't dismissed yet. */
export function usePaymentNotices() {
  return useQuery({
    queryKey: NOTICES_KEY,
    queryFn: async () => (await payoutsAPI.notices()).data.items,
    refetchInterval: 60_000,
    retry: 1,
  });
}

export function useDismissPaymentNotices() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (references: string[]) => payoutsAPI.noticesSeen(references),
    onMutate: () => queryClient.setQueryData(NOTICES_KEY, []),
    onSettled: () => queryClient.invalidateQueries({ queryKey: NOTICES_KEY }),
  });
}
