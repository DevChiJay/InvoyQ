// User Types
export interface User {
  id: string; // MongoDB ObjectId
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_verified: boolean; // NEW - email verification status
  is_pro: boolean;
  is_admin: boolean; // Admin flag
  subscription_status: string | null;
  subscription_provider: string | null; // NEW
  subscription_start_date: string | null; // NEW
  subscription_end_date: string | null; // NEW
  // Business/Profile details
  avatar_url: string | null;
  phone: string | null;
  company_name: string | null;
  company_logo_url: string | null;
  company_address: string | null;
  tax_id: string | null;
  website: string | null;
  // OAuth and password fields
  oauth_provider: string | null; // 'google' if OAuth user
  has_password: boolean; // true if user has set a password
}

export interface UserUpdate {
  full_name?: string;
  phone?: string;
  avatar_url?: string;
  company_name?: string;
  company_logo_url?: string;
  company_address?: string;
  tax_id?: string;
  website?: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface LoginRequest {
  username: string; // OAuth2 uses 'username' field (but we send email)
  password: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
  full_name: string;
}

// Client Types
export interface Client {
  id: string; // MongoDB ObjectId
  name: string;
  email: string | null;
  phone: string | null;
  address: string | null;
  created_at?: string | null; // ISO datetime
}

export interface ClientCreate {
  name: string;
  email: string;
  phone?: string;
  address?: string;
}

export interface ClientUpdate {
  name?: string;
  email?: string;
  phone?: string;
  address?: string;
}

// Client Stats Types
export interface ClientStats {
  total_count: number;
}

export interface ClientStatsResponse {
  stats: ClientStats;
}

// Invoice Types
export interface UserBusinessInfo {
  full_name?: string;
  email: string;
  phone?: string;
  company_name?: string;
  company_logo_url?: string;
  company_address?: string;
  tax_id?: string;
  website?: string;
}

export interface InvoiceItem {
  product_id: string | null; // NEW - reference to product
  description: string;
  quantity: string; // Decimal as string
  unit_price: string; // Decimal as string
  tax_rate: string; // Decimal as string (percentage)
  amount: string; // Decimal as string
}

export interface InvoiceEvent {
  action: string; // 'created' | 'sent' | 'paid' | 'status_changed' | 'updated' | 'deleted'
  timestamp: string; // ISO datetime
  details: Record<string, unknown>;
}

export interface Invoice {
  id: string; // MongoDB ObjectId
  user_id: string; // MongoDB ObjectId
  client_id: string; // MongoDB ObjectId
  number: string | null;
  status: "draft" | "sent" | "paid" | "overdue" | "cancelled";
  issued_date: string | null; // YYYY-MM-DD
  due_date: string | null; // YYYY-MM-DD
  currency: string; // ISO 4217 (NGN, USD, etc.)
  discount: string; // Decimal as string (percentage 0-100)
  subtotal: string | null; // Decimal as string
  tax: string | null; // Decimal as string
  total: string | null; // Decimal as string
  notes: string | null;
  pdf_url: string | null;
  payment_link: string | null;
  items: InvoiceItem[];
  events: InvoiceEvent[]; // NEW - audit trail
  user_business_info: UserBusinessInfo | null; // NEW
  /** Populated by the API from client_id on list and detail responses. */
  client?: Pick<Client, "id" | "name" | "email"> | null;
  // Online payments (read-only). Optional: the invoice generator builds previews without them.
  amount_paid?: string; // Decimal as string
  balance_due?: string; // Decimal as string
  payment_state?: PaymentState;
  paid_at?: string | null; // ISO datetime
  /** Public pay link and its QR (PNG data URI); single-invoice responses only. */
  pay_url?: string | null;
  pay_qr?: string | null;
  created_at: string; // ISO datetime
  updated_at: string; // ISO datetime
}

/** What the user did to an invoice's status (POST /v1/invoices/{id}/status). */
export type InvoiceAction = "share" | "undo_share" | "mark_paid" | "mark_unpaid" | "cancel" | "reopen";

export type PaymentState = "unpaid" | "part_paid" | "paid";

export type PayoutState = "not_set_up" | "pending" | "active" | "needs_fixing";

export interface PayoutAccount {
  bank_name: string;
  account_name: string;
  account_last4: string;
}

export interface PayoutBankDetails {
  bank_name: string | null;
  account_number: string | null;
  account_name: string | null;
}

/** GET /v1/admin/payouts. Has full account numbers: admin area only. */
export interface AdminPayout {
  user_id: string;
  email: string | null;
  business_name: string | null;
  status: PayoutState;
  off_reason: string | null;
  account:
    | (PayoutAccount & {
        active: boolean;
        subaccount_code: string;
        mode: "test" | "live";
        checked_with_paystack: boolean | null;
        approved_at: string | null;
      })
    | null;
  request:
    | (PayoutBankDetails & {
        id: string;
        status: "pending" | "needs_fixing";
        reason: string | null;
        name_checked: boolean;
        submitted_at: string;
      })
    | null;
}

/** 409 from POST /v1/admin/payouts/{user_id}/approve. */
export interface PayoutApprovalError {
  code: "refused" | "mismatch" | "needs_confirmation";
  detail: string;
  details: { submitted: PayoutBankDetails; paystack: PayoutBankDetails; problem: string | null } | null;
}

/** GET /v1/payouts: the bank account invoice payments settle to. */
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
  pro_removes_fee?: boolean;
}

export interface Bank {
  name: string;
  code: string;
}

export interface PaymentNotice {
  reference: string;
  invoice_id: string | null;
  invoice_number: string;
  amount: string;
  currency: string;
  paid_at: string;
}

/** What the public pay page may see of an invoice (GET /v1/pay/{token}). */
export interface PublicInvoice {
  business_name: string;
  business_logo_url: string | null;
  number: string;
  issued_date: string | null;
  due_date: string | null;
  currency: string;
  items: Array<{ description: string; quantity: string; amount: string }>;
  total: string;
  amount_paid: string;
  balance_due: string;
  payment_state: PaymentState;
  paid_at: string | null;
  cancelled: boolean;
  payable: boolean;
  needs_email: boolean;
}

export interface ProductItemReference {
  product_id: string;
  quantity: string; // Decimal as string
}

export interface InvoiceCreate {
  client_id: string; // MongoDB ObjectId
  number?: string;
  status?: string;
  issued_date?: string;
  due_date?: string | null; // null = no due date
  currency?: string;
  discount?: string; // Decimal as string (percentage 0-100)
  subtotal?: string; // Decimal as string
  tax?: string; // Decimal as string
  total?: string; // Decimal as string
  notes?: string;
  payment_link?: string;
  items?: InvoiceItem[]; // manual items
  product_items?: ProductItemReference[]; // NEW - products from catalog
}

export interface InvoiceUpdate {
  client_id?: string; // MongoDB ObjectId
  number?: string;
  status?: string;
  issued_date?: string;
  due_date?: string | null; // null = no due date
  currency?: string;
  discount?: string; // Decimal as string (percentage 0-100)
  subtotal?: string; // Decimal as string
  tax?: string; // Decimal as string
  total?: string; // Decimal as string
  notes?: string;
  pdf_url?: string;
  payment_link?: string;
  items?: InvoiceItem[]; // Replace all items if provided
}

export interface InvoiceListParams {
  status?: "draft" | "sent" | "paid" | "overdue" | "cancelled";
  client_id?: string; // MongoDB ObjectId
  limit?: number;
  skip?: number;
  due_from?: string;
  due_to?: string;
  search?: string; // Search by invoice number or client name
  sort_by?:
    | "number"
    | "issued_date"
    | "due_date"
    | "total"
    | "status"
    | "created_at";
  sort_order?: 1 | -1; // 1=ascending, -1=descending
}

export interface InvoiceListResponse {
  items: Invoice[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

// Invoice Stats Types
export interface InvoiceStats {
  total_revenue: string; // Decimal as string
  paid_amount: string; // Decimal as string
  pending_amount: string; // Decimal as string
  owed_amount: string; // Decimal as string: still to come on sent and overdue invoices
  owed_count: number;
  draft_amount: string; // Decimal as string
  overdue_amount: string; // Decimal as string
  cancelled_amount: string; // Decimal as string
  total_count: number;
  paid_count: number;
  pending_count: number;
  draft_count: number;
  overdue_count: number;
  cancelled_count: number;
  currency: string;
}

export interface InvoiceStatsResponse {
  stats: InvoiceStats;
  by_currency?: InvoiceStats[];
  date_from?: string;
  date_to?: string;
}

export interface InvoiceStatsParams {
  date_from?: string;
  date_to?: string;
  currency?: string;
}

// Extraction Types - Backend Response Format
export interface BackendExtractionData {
  jobs?: string[];
  /** Per-line items (newer extractor responses). Preferred over `jobs` + `amount` when present. */
  items?: Array<{ description: string; quantity?: number | null; unit_price?: number | null }>;
  deadlines?: string[];
  payment_terms?: string | null;
  amount?: number | null;
  currency?: string | null;
  client_name?: string | null;
  client_email?: string | null;
  client_address?: string | null;
  sender_name?: string | null;
  sender_email?: string | null;
  sender_address?: string | null;
  status?: string | null;
  confidence?: number;
}

export interface BackendExtractionResponse {
  extraction_id: string; // MongoDB ObjectId
  parsed: BackendExtractionData;
}

// Frontend Display Format (transformed from backend)
export interface ExtractedData {
  client?: {
    name?: string;
    email?: string;
    phone?: string;
    address?: string;
  };
  invoice_details?: {
    number?: string;
    issued_date?: string;
    due_date?: string;
    currency?: string;
  };
  line_items?: Array<{
    description: string;
    quantity: number;
    unit_price: number;
    amount?: number;
  }>;
  financial?: {
    subtotal?: number;
    tax?: number;
    total?: number;
  };
  notes?: string;
  confidence?: number;
  /** Line-item descriptions whose price the AI could not determine. */
  needs_review?: string[];
}

export interface ExtractionResponse {
  extraction_id: string; // MongoDB ObjectId
  parsed: ExtractedData;
}

// Pro subscription (GET /v1/payments/subscription). Timestamps are naive UTC ISO strings.
export interface Subscription {
  plan: "free" | "pro";
  /** "active" | "non-renewing" | "attention" | "cancelled" | other, or null when never subscribed */
  status: string | null;
  current_period_end: string | null;
  /** Only set while the subscription renews */
  next_charge_date: string | null;
  cancel_at_period_end: boolean;
  /**
   * A Paystack subscription is stored as active or failing (attention). It blocks a new checkout
   * (409), so the way forward is "Update card", even when the plan is "free" because the paid
   * period has run out.
   */
  has_open_subscription: boolean;
}

/** GET /v1/payments/verify/{reference} once Paystack has settled (HTTP 200). */
export interface VerifiedPayment extends Subscription {
  payment_status: "success" | "failed";
}

/** POST /v1/payments/subscribe */
export interface CheckoutSession {
  authorization_url: string;
  reference: string;
}

// Plan usage (GET /v1/usage)
export interface UsageCounter {
  used: number;
  /** null means unlimited */
  limit: number | null;
}

export interface Usage {
  plan: "free" | "pro";
  period: string; // YYYY-MM
  resets_at: string; // ISO, start of next month (UTC)
  invoices: UsageCounter;
  extractions: UsageCounter;
  /** False until online payments are connected; the UI offers "contact us" instead. */
  payments_enabled: boolean;
  /** AI extractions a Pro plan allows per month; null means unlimited. Not sent to the apps. */
  pro_extractions_limit?: number | null;
}

// Dashboard Types
export interface DashboardStats {
  total_clients: number;
  total_invoices: number;
  total_revenue: number;
  pending_amount: number;
  overdue_invoices: number;
}

// API Error Response
export interface APIError {
  detail: string | { msg: string; type: string }[];
}

// Pagination Types
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

// Product Types (NEW)
export interface Product {
  id: string; // MongoDB ObjectId
  user_id: string; // MongoDB ObjectId
  sku: string; // unique per user, max 100 chars
  name: string; // max 255 chars
  description: string | null; // max 1000 chars
  category: string | null; // max 100 chars, optional
  unit_price: string; // Decimal as string
  tax_rate: string; // Decimal as string (percentage, 0-100)
  currency: string; // ISO 4217, uppercase
  quantity_available: number; // integer
  is_active: boolean;
  created_at: string; // ISO datetime
  updated_at: string; // ISO datetime
}

export interface ProductCreate {
  sku?: string; // omit to get the next auto SKU (PROD-0001, …)
  name: string;
  description?: string;
  category?: string;
  unit_price: string; // Decimal as string
  tax_rate?: string; // Default "0.00"
  currency?: string; // Default "NGN"
  quantity_available?: number; // Default 0
  is_active?: boolean; // Default true
}

export interface ProductUpdate {
  sku?: string;
  name?: string;
  description?: string;
  category?: string;
  unit_price?: string; // Decimal as string
  tax_rate?: string;
  currency?: string;
  quantity_available?: number;
  is_active?: boolean;
}

export interface ProductQuantityAdjustment {
  adjustment: number; // positive or negative, non-zero
}

export type ProductListResponse = PaginatedResponse<Product>;

// Product Stats Types
export interface ProductStats {
  total_count: number;
  active_count: number;
  inactive_count: number;
  low_stock_count: number;
  out_of_stock_count: number;
  total_inventory_value: string; // Decimal as string
  currency: string;
}

export interface ProductStatsResponse {
  stats: ProductStats;
}

// Expense Types (NEW)
export interface Expense {
  id: string; // MongoDB ObjectId
  user_id: string; // MongoDB ObjectId
  category: string; // lowercase, max 100 chars
  description: string; // max 500 chars
  amount: string; // Decimal as string
  currency: string; // ISO 4217, uppercase
  vendor: string | null; // max 255 chars
  expense_date: string; // YYYY-MM-DD
  receipt_url: string | null; // max 500 chars
  tags: string[]; // lowercase, trimmed, deduplicated
  created_at: string; // ISO datetime
  updated_at: string; // ISO datetime
}

export interface ExpenseCreate {
  category: string; // auto-lowercased
  description: string;
  amount: string; // Decimal as string, must be > 0
  currency?: string; // Default "NGN"
  vendor?: string;
  expense_date: string; // YYYY-MM-DD
  receipt_url?: string;
  tags?: string[]; // auto-lowercased, trimmed, deduplicated
}

export interface ExpenseUpdate {
  category?: string;
  description?: string;
  amount?: string; // Decimal as string
  currency?: string;
  vendor?: string;
  expense_date?: string; // YYYY-MM-DD
  receipt_url?: string;
  tags?: string[];
}

export interface ExpenseSummary {
  category: string;
  total_amount: string; // Decimal as string
  count: number;
  currency: string;
}

export interface ExpenseSummaryResponse {
  summaries: ExpenseSummary[];
  grand_total: string; // Decimal as string
  period_start: string | null; // YYYY-MM-DD
  period_end: string | null; // YYYY-MM-DD
}

export type ExpenseListResponse = PaginatedResponse<Expense>;

// Common expense categories for autocomplete
export const EXPENSE_CATEGORIES = [
  "office",
  "travel",
  "utilities",
  "software",
  "hardware",
  "supplies",
  "rent",
  "salaries",
  "marketing",
  "meals",
  "transportation",
  "professional_services",
  "insurance",
  "taxes",
  "maintenance",
  "other",
] as const;

// Monthly Stats Types
export interface TopProduct {
  product_id: string;
  name: string;
  quantity_sold: number;
}

export interface MonthlyStats {
  month: number;
  year: number;
  total_revenue: string; // Decimal as string
  total_expenses: string; // Decimal as string
  net_income: string; // Decimal as string
  total_invoices: number;
  paid_invoices: number;
  unpaid_invoices: number;
  /** Invoices in the month by status; only statuses that occur are listed. Absent on older backends. */
  status_counts?: Record<string, number>;
  total_products_sold: number;
  top_products: TopProduct[];
  new_clients: number;
  period_start: string; // YYYY-MM-DD
  period_end: string; // YYYY-MM-DD
  currency: string;
}

export interface MonthTrendPoint {
  month: number;
  year: number;
  revenue: string; // Decimal as string
  expenses: string;
  net_income: string;
  total_invoices: number;
  paid_invoices: number;
}

export interface DailyPoint {
  date: string; // YYYY-MM-DD
  revenue: string;
  expenses: string;
}

/** GET /v1/stats/trend: the N months ending at the selected month, plus its daily figures. */
export interface StatsTrend {
  currency: string;
  month: number;
  year: number;
  months: MonthTrendPoint[];
  daily: DailyPoint[];
}

export interface StatsTrendResponse {
  trend: StatsTrend;
}

export interface MonthlyStatsParams {
  month: number;
  year: number;
  currency: string;
}

export interface MonthlyStatsResponse {
  stats: MonthlyStats;
}

// Admin Types
export interface AdminUser {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_verified: boolean;
  is_pro: boolean;
  is_admin: boolean;
  avatar_url: string | null;
  /** "web" | "ios" | "android", or "mobile" for older app signups */
  registration_source: string | null;
  /** "How did you hear about InvoyQ?" (null = not answered) */
  referral_source: string | null;
  referral_source_other: string | null;
  created_at: string;
  updated_at: string;
  subscription_status: string | null;
  subscription_provider: string | null;
  /** Null for a grant with no end date */
  subscription_end_date: string | null;
  /** is_pro and not expired: what the plan limits use */
  pro_active: boolean;
  company_name: string | null;
  phone: string | null;
  invoice_count: number;
  /** This month's plan usage */
  usage_invoices: number;
  usage_extractions: number;
}

export interface AdminUserListResponse {
  items: AdminUser[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface AdminUserListParams {
  search?: string;
  is_active?: boolean;
  is_pro?: boolean;
  registration_source?: string;
  limit?: number;
  skip?: number;
  sort_by?: string;
  sort_order?: 1 | -1;
}

export interface AdminUserUpdate {
  full_name?: string;
  email?: string;
  is_active?: boolean;
  is_pro?: boolean;
  /** With is_pro: true, how long the grant lasts. Omit for no end date. */
  pro_days?: number;
}

export interface BulkProRequest {
  user_ids?: string[];
  emails?: string[];
  is_pro: boolean;
  days?: number;
}

export interface BulkProResponse {
  updated: number;
  not_found: string[];
}

export interface AdminUserInvoice {
  id: string;
  number: string;
  status: string;
  currency: string;
  subtotal: string;
  tax: string;
  total: string;
  issued_date: string;
  due_date: string;
  client_name: string | null;
  created_at: string;
}

export interface AdminUserInvoicesResponse {
  user_id: string;
  user_email: string;
  user_name: string | null;
  items: AdminUserInvoice[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}
