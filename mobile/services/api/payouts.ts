import { apiClient } from "./client";
import type {
  Bank,
  ConnectPayoutsRequest,
  PaymentNotice,
  PayoutStatus,
} from "@/types/payouts";

export const payoutsApi = {
  get: async (): Promise<PayoutStatus> =>
    (await apiClient.get<PayoutStatus>("/payouts")).data,

  banks: async (): Promise<Bank[]> =>
    (await apiClient.get<{ items: Bank[] }>("/payouts/banks")).data.items,

  resolve: async (bank_code: string, account_number: string): Promise<string | null> =>
    (
      await apiClient.post<{ account_name: string | null }>("/payouts/resolve", {
        bank_code,
        account_number,
      })
    ).data.account_name,

  connect: async (data: ConnectPayoutsRequest): Promise<PayoutStatus> =>
    (await apiClient.put<PayoutStatus>("/payouts", data)).data,

  disconnect: async (): Promise<PayoutStatus> =>
    (await apiClient.delete<PayoutStatus>("/payouts")).data,

  notices: async (): Promise<PaymentNotice[]> =>
    (await apiClient.get<{ items: PaymentNotice[] }>("/payouts/notices")).data
      .items,

  noticesSeen: async (references: string[]): Promise<void> => {
    await apiClient.post("/payouts/notices/seen", { references });
  },
};
