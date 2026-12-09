import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { usersAPI, paymentsAPI } from '@/lib/api';
import { USAGE_QUERY_KEY } from '@/lib/hooks/use-usage';
import type { CheckoutSession, Subscription } from '@/types/api';

export interface SubscriptionStatus {
  is_pro: boolean;
  subscription_status: string | null;
  subscription_provider: string | null;
  subscription_start_date: string | null;
  subscription_end_date: string | null;
  days_remaining: number | null;
}

export const SUBSCRIPTION_QUERY_KEY = ['subscription', 'summary'] as const;

// Subscription status, read from the signed-in user's own record (GET /v1/me).
export function useSubscriptionStatus() {
  return useQuery<SubscriptionStatus>({
    queryKey: ['subscription', 'status'],
    queryFn: async () => {
      const { data: user } = await usersAPI.getMe();
      const end = user.subscription_end_date;
      const daysRemaining = end
        ? Math.ceil((new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(end) ? end : `${end}Z`).getTime() - Date.now()) / 86_400_000)
        : null;
      return {
        is_pro: user.is_pro,
        subscription_status: user.subscription_status,
        subscription_provider: user.subscription_provider,
        subscription_start_date: user.subscription_start_date,
        subscription_end_date: end,
        days_remaining: daysRemaining,
      };
    },
  });
}

/** Plan summary for the billing page (GET /v1/payments/subscription). */
export function useSubscription() {
  return useQuery<Subscription>({
    queryKey: SUBSCRIPTION_QUERY_KEY,
    queryFn: async () => (await paymentsAPI.getSubscription()).data,
    staleTime: 30_000,
    retry: 1,
  });
}

/** Refetch everything that shows the plan: usage, subscription summary and the user record. */
export function useRefreshPlan() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: USAGE_QUERY_KEY }),
      queryClient.invalidateQueries({ queryKey: ['subscription'] }),
      queryClient.invalidateQueries({ queryKey: ['user'] }),
    ]);
}

/** A readable message for a failed payments request. */
export function paymentErrorMessage(error: unknown): string {
  if (isAxiosError(error)) {
    const status = error.response?.status;
    if (status === 503) return 'Online payment isn’t available right now. Please try again later.';
    if (status === 502) return 'Paystack couldn’t be reached. Please try again in a moment.';
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string' && detail) return detail;
  }
  return 'Something went wrong. Please try again.';
}

/**
 * Start Paystack checkout. If a checkout was opened in the last 10 minutes the server answers
 * 409 with its `authorization_url`; we continue with that one instead of failing.
 */
export function useStartCheckout() {
  const refreshPlan = useRefreshPlan();

  return useMutation<CheckoutSession, unknown>({
    mutationFn: async () => {
      try {
        return (await paymentsAPI.subscribe()).data;
      } catch (error) {
        if (isAxiosError(error) && error.response?.status === 409) {
          const data = error.response.data;
          if (typeof data?.authorization_url === 'string' && data.authorization_url) {
            return { authorization_url: data.authorization_url, reference: String(data.reference ?? '') };
          }
          // Already subscribed: the plan on screen is stale.
          void refreshPlan();
        }
        throw error;
      }
    },
  });
}

export function useCancelSubscription() {
  const refreshPlan = useRefreshPlan();

  return useMutation<Subscription, unknown>({
    mutationFn: async () => (await paymentsAPI.cancelSubscription()).data,
    onSuccess: () => {
      void refreshPlan();
    },
  });
}

/** The Paystack-hosted page where the customer changes their card. */
export function useUpdateCardLink() {
  return useMutation<string, unknown>({
    mutationFn: async () => (await paymentsAPI.getUpdateCardLink()).data.url,
  });
}

// Send invoice reminder
export function useSendReminder() {
  return useMutation<{ status: string; invoice_id: string }, Error, string>({
    mutationFn: async (invoiceId) => {
      const response = await paymentsAPI.sendReminder(invoiceId);
      return response.data;
    },
  });
}
