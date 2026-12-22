/** GET /payouts: the bank account invoice payments settle to. */
export interface PayoutStatus {
  available: boolean;
  connected: boolean;
  bank_code: string | null;
  bank_name: string | null;
  account_name: string | null;
  account_last4: string | null;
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
