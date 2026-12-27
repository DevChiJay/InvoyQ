export type PayoutState = "not_set_up" | "pending" | "active" | "needs_fixing";

export interface PayoutAccount {
  bank_name: string;
  account_name: string;
  account_last4: string;
}

/** GET /payouts: the bank account invoice payments settle to. */
export interface PayoutStatus {
  available: boolean;
  status: PayoutState;
  /** What needs fixing, when the status or the request says so. */
  reason: string | null;
  /** Where payments go now; null unless the status is "active". */
  account: PayoutAccount | null;
  /** Details waiting for approval. With an active account, this is a bank change. */
  request: (PayoutAccount & { status: "pending" | "needs_fixing" }) | null;
  fee_percent: string;
  fee_cap: string; // naira
  paystack_fee_text: string;
}

export interface Bank {
  name: string;
  code: string;
}

export interface ConnectPayoutsRequest {
  bank_code: string;
  account_number: string;
  account_name: string;
}

export interface PaymentNotice {
  reference: string;
  invoice_id: string | null;
  invoice_number: string;
  amount: string;
  currency: string;
  paid_at: string;
}
