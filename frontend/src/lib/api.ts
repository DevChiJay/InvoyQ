import axios from "axios";
import { logger } from "@/lib/logger";
import type {
  User,
  UserUpdate,
  Client,
  ClientCreate,
  ClientUpdate,
  ClientStatsResponse,
  Invoice,
  InvoiceCreate,
  InvoiceUpdate,
  InvoiceListParams,
  InvoiceListResponse,
  InvoiceStatsResponse,
  InvoiceStatsParams,
  BackendExtractionResponse,
  BackendExtractionData,
  Subscription,
  VerifiedPayment,
  CheckoutSession,
  AuthResponse,
  Product,
  ProductCreate,
  ProductUpdate,
  ProductQuantityAdjustment,
  ProductListResponse,
  ProductStatsResponse,
  Expense,
  ExpenseCreate,
  ExpenseUpdate,
  ExpenseListResponse,
  ExpenseSummaryResponse,
  MonthlyStatsParams,
  MonthlyStatsResponse,
  StatsTrendResponse,
  Usage,
  AdminPayout,
  AdminUser,
  AdminUserListResponse,
  AdminUserListParams,
  AdminUserUpdate,
  BulkProRequest,
  BulkProResponse,
  AdminUserInvoicesResponse,
  Bank,
  PaymentNotice,
  PayoutStatus,
  PublicInvoice,
} from "@/types/api";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// Create axios instance with base configuration
export const api = axios.create({
  baseURL: API_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

// Request interceptor - Add auth token to requests
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("access_token");
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  },
);

let isRefreshing = false;
let failedQueue: Array<{
  resolve: (value?: unknown) => void;
  reject: (reason?: unknown) => void;
}> = [];

const processQueue = (error: unknown, token: string | null = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve(token);
    }
  });
  failedQueue = [];
};

// Response interceptor - Handle common errors and auto-refresh
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // Handle 401 errors (unauthorized) - attempt token refresh
    if (error.response?.status === 401 && !originalRequest._retry) {
      // Don't retry refresh endpoint itself - clear tokens and redirect
      if (originalRequest.url?.includes("/auth/refresh")) {
        localStorage.removeItem("access_token");
        localStorage.removeItem("refresh_token");
        window.location.href = "/login";
        return Promise.reject(error);
      }

      // Don't attempt refresh for other auth endpoints (login, register, etc.)
      // Let the error propagate so the form can display it to the user
      if (originalRequest.url?.includes("/v1/auth/")) {
        return Promise.reject(error);
      }

      if (isRefreshing) {
        // Queue the request until refresh is complete
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((token) => {
            originalRequest.headers.Authorization = `Bearer ${token}`;
            return api(originalRequest);
          })
          .catch((err) => Promise.reject(err));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refreshToken = localStorage.getItem("refresh_token");

      if (!refreshToken) {
        localStorage.removeItem("access_token");
        window.location.href = "/login";
        return Promise.reject(error);
      }

      try {
        logger.info("Attempting to refresh access token...");
        const response = await axios.post(`${API_URL}/v1/auth/refresh`, {
          refresh_token: refreshToken,
        });

        const { access_token, refresh_token: newRefreshToken } = response.data;

        // Store new tokens
        localStorage.setItem("access_token", access_token);
        localStorage.setItem("refresh_token", newRefreshToken);

        logger.info("Token refresh successful");

        // Update authorization header
        originalRequest.headers.Authorization = `Bearer ${access_token}`;

        // Process queued requests
        processQueue(null, access_token);

        // Retry original request
        return api(originalRequest);
      } catch (refreshError) {
        // Refresh failed - clear tokens and redirect to login
        logger.error("Token refresh failed:", refreshError);
        processQueue(refreshError, null);
        localStorage.removeItem("access_token");
        localStorage.removeItem("refresh_token");
        window.location.href = "/login";
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    return Promise.reject(error);
  },
);

// API endpoints
export const authAPI = {
  logout: () => {
    const refreshToken = localStorage.getItem("refresh_token");
    // If no refresh token, just resolve
    if (!refreshToken)
      return Promise.resolve({ data: { message: "No refresh token" } });
    return api.post<{ message: string }>("/v1/auth/logout", {
      refresh_token: refreshToken,
    });
  },
  login: (email: string, password: string) => {
    // Backend uses OAuth2PasswordRequestForm which expects form data with 'username' and 'password'
    const formData = new URLSearchParams();
    formData.append("username", email); // OAuth2 uses 'username' field
    formData.append("password", password);

    return api.post<AuthResponse>("/v1/auth/login", formData, {
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
      },
    });
  },

  register: (email: string, password: string, full_name: string) =>
    api.post<User>("/v1/auth/register", { email, password, full_name }),

  // Email verification (NEW)
  verifyEmail: (token: string) =>
    api.get<{ message: string; email: string }>("/v1/auth/verify-email", {
      params: { token },
    }),

  resendVerification: (email: string) =>
    api.post<{ message: string }>("/v1/auth/resend-verification", { email }),

  // Password reset
  requestPasswordReset: (email: string) =>
    api.post<{ message: string }>("/v1/auth/request-password-reset", { email }),

  resetPassword: (token: string, new_password: string) =>
    api.post<{ message: string }>("/v1/auth/reset-password", {
      token,
      new_password,
    }),

  // Google OAuth (NEW)
  googleAuth: (token: string) =>
    api.post<AuthResponse>("/v1/auth/google", { token }),

  getCurrentUser: () => api.get<User>("/v1/me"),
};

export const usersAPI = {
  getMe: () => api.get<User>("/v1/me"),

  updateProfile: (data: UserUpdate) => api.patch<User>("/v1/me", data),

  uploadAvatar: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return api.post<{ url: string; message: string }>(
      "/v1/upload-avatar",
      formData,
      {
        headers: {
          "Content-Type": "multipart/form-data",
        },
      },
    );
  },

  uploadLogo: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return api.post<{ url: string; message: string }>(
      "/v1/upload-logo",
      formData,
      {
        headers: {
          "Content-Type": "multipart/form-data",
        },
      },
    );
  },

  changePassword: (current_password: string, new_password: string) =>
    api.post<{ message: string }>("/v1/change-password", {
      current_password,
      new_password,
    }),

  setPassword: (new_password: string) =>
    api.post<{ message: string }>("/v1/set-password", {
      new_password,
    }),
};

export const clientsAPI = {
  getAll: (limit?: number, skip?: number, search?: string) =>
    api.get<Client[]>("/v1/clients", { params: { limit, skip, search } }),

  getById: (id: string) => api.get<Client>(`/v1/clients/${id}`),

  create: (data: ClientCreate) => api.post<Client>("/v1/clients", data),

  update: (id: string, data: ClientUpdate) =>
    api.put<Client>(`/v1/clients/${id}`, data),

  delete: (id: string) => api.delete(`/v1/clients/${id}`),

  getStats: () => api.get<ClientStatsResponse>("/v1/clients/stats"),
};

export const invoicesAPI = {
  getAll: (params?: InvoiceListParams) =>
    api.get<InvoiceListResponse>("/v1/invoices", { params }),

  getById: (id: string) => api.get<Invoice>(`/v1/invoices/${id}`),

  create: (data: InvoiceCreate) => api.post<Invoice>("/v1/invoices", data),

  update: (id: string, data: InvoiceUpdate) =>
    api.put<Invoice>(`/v1/invoices/${id}`, data),

  delete: (id: string) => api.delete(`/v1/invoices/${id}`),

  sendEmail: (id: string, email?: string) =>
    api.post<{ message: string }>(`/v1/invoices/${id}/send`, { email }),

  getStats: (params?: InvoiceStatsParams) =>
    api.get<InvoiceStatsResponse>("/v1/invoices/stats", { params }),
};

export const generateAPI = {
  generateInvoice: (data: {
    client_id: string;
    extraction_id?: string;
    items?: Array<{
      description: string;
      quantity: string;
      unit_price: string;
      amount?: string;
    }>;
    issued_date?: string;
    due_date?: string;
    subtotal?: string;
    tax?: string;
    total?: string;
    number?: string;
    payment_provider?: "paystack";
    payment_link?: string;
    currency?: string;
  }) => api.post<Invoice>("/v1/generate-invoice", data),
};

export const extractionAPI = {
  extractJobDetails: (formData: FormData) =>
    api.post<BackendExtractionResponse>("/v1/extract-job-details", formData, {
      headers: { "Content-Type": "multipart/form-data" },
    }),
};

export const freeExtractionAPI = {
  extractInvoice: (text: string) => {
    const formData = new FormData();
    formData.append("text", text);
    return api.post<BackendExtractionData>(
      "/v1/free-extract-invoice",
      formData,
      {
        headers: { "Content-Type": "multipart/form-data" },
      },
    );
  },
};

export const paymentsAPI = {
  /** Starts Paystack checkout. A recent open checkout comes back as a 409 carrying its URL. */
  subscribe: () => api.post<CheckoutSession>("/v1/payments/subscribe"),

  /** 200 with the settled payment, or 202 `{status: "pending"}` while Paystack hasn't settled. */
  verify: (reference: string) =>
    api.get<VerifiedPayment | { status: "pending" }>(
      `/v1/payments/verify/${encodeURIComponent(reference)}`,
    ),

  getSubscription: () => api.get<Subscription>("/v1/payments/subscription"),

  cancelSubscription: () =>
    api.post<Subscription>("/v1/payments/subscription/cancel"),

  getUpdateCardLink: () =>
    api.get<{ url: string }>("/v1/payments/subscription/update-card"),

  sendReminder: (invoice_id: string) =>
    api.post<{ status: string; invoice_id: string }>(
      "/v1/send-reminder",
      null,
      { params: { invoice_id } },
    ),
};

/** Settings › Get paid, and the dashboard's "Payment received" notices. */
export const payoutsAPI = {
  get: () => api.get<PayoutStatus>("/v1/payouts"),
  banks: () => api.get<{ items: Bank[] }>("/v1/payouts/banks"),
  resolve: (bank_code: string, account_number: string) =>
    api.post<{ account_name: string | null }>("/v1/payouts/resolve", { bank_code, account_number }),
  connect: (data: { bank_code: string; account_number: string; account_name: string }) =>
    api.put<PayoutStatus>("/v1/payouts", data),
  disconnect: () => api.delete<PayoutStatus>("/v1/payouts"),
  notices: () => api.get<{ items: PaymentNotice[] }>("/v1/payouts/notices"),
  noticesSeen: (references: string[]) => api.post("/v1/payouts/notices/seen", { references }),
};

/** Public pay page. Plain axios: customers have no login, and a stored token must not be sent. */
const payUrl = (token: string, path = "") => `${API_URL}/v1/pay/${encodeURIComponent(token)}${path}`;
export const payAPI = {
  get: (token: string) => axios.get<PublicInvoice>(payUrl(token)),
  opened: (token: string) => axios.post(payUrl(token, "/opened")),
  checkout: (token: string, email?: string) =>
    axios.post<{ authorization_url: string }>(payUrl(token, "/checkout"), { email }),
  status: (token: string, reference: string) =>
    axios.get<{ result: "success" | "pending" | "failed" | "mismatch"; invoice: PublicInvoice }>(
      payUrl(token, "/status"),
      { params: { reference } },
    ),
};

// Products API (NEW)
export const productsAPI = {
  getAll: (params?: {
    is_active?: boolean;
    search?: string;
    stock_status?: "in" | "low" | "out";
    skip?: number;
    limit?: number;
    sort_by?: string;
    sort_order?: 1 | -1;
  }) => api.get<ProductListResponse>("/v1/products", { params }),

  getById: (id: string) => api.get<Product>(`/v1/products/${id}`),

  create: (data: ProductCreate) => api.post<Product>("/v1/products", data),

  /** Suggested next auto SKU (PROD-0001, …); not reserved */
  getNextSku: () => api.get<{ sku: string }>("/v1/products/next-sku"),

  update: (id: string, data: ProductUpdate) =>
    api.put<Product>(`/v1/products/${id}`, data),

  delete: (id: string) => api.delete(`/v1/products/${id}`),

  adjustQuantity: (id: string, data: ProductQuantityAdjustment) =>
    api.patch<Product>(`/v1/products/${id}/adjust-quantity`, data),

  getStats: () => api.get<ProductStatsResponse>("/v1/products/stats"),
};

// Expenses API (NEW)
export const expensesAPI = {
  getAll: (params?: {
    category?: string;
    date_from?: string;
    date_to?: string;
    period?: "week" | "month" | "year";
    reference_date?: string;
    tags?: string[];
    skip?: number;
    limit?: number;
    sort_by?: string;
    sort_order?: 1 | -1;
  }) => {
    // Handle tags array - backend accepts repeated params
    const queryParams = new URLSearchParams();
    if (params) {
      Object.entries(params).forEach(([key, value]) => {
        if (key === "tags" && Array.isArray(value)) {
          value.forEach((tag) => queryParams.append("tags", tag));
        } else if (value !== undefined && value !== null) {
          queryParams.append(key, String(value));
        }
      });
    }
    return api.get<ExpenseListResponse>(
      `/v1/expenses?${queryParams.toString()}`,
    );
  },

  getById: (id: string) => api.get<Expense>(`/v1/expenses/${id}`),

  create: (data: ExpenseCreate) => api.post<Expense>("/v1/expenses", data),

  update: (id: string, data: ExpenseUpdate) =>
    api.put<Expense>(`/v1/expenses/${id}`, data),

  delete: (id: string) => api.delete(`/v1/expenses/${id}`),

  getCategories: () => api.get<string[]>("/v1/expenses/categories"),

  getSummary: (params?: {
    category?: string;
    date_from?: string;
    date_to?: string;
    period?: "week" | "month" | "year";
    reference_date?: string;
  }) => api.get<ExpenseSummaryResponse>("/v1/expenses/summary", { params }),
};

// Plan usage API
export const usageAPI = {
  get: () => api.get<Usage>("/v1/usage"),
};

// Stats API
export const statsAPI = {
  getMonthlyStats: (params: MonthlyStatsParams) =>
    api.get<MonthlyStatsResponse>("/v1/stats/monthly", { params }),

  getTrend: (params: MonthlyStatsParams & { months?: number }) =>
    api.get<StatsTrendResponse>("/v1/stats/trend", { params }),
};

// Demo extraction helper - uses the same endpoint as authenticated extraction
export const demoExtract = async (text: string) => {
  const formData = new FormData();
  formData.append("text", text);
  // file field is not added, will be null on backend
  return extractionAPI.extractJobDetails(formData);
};

// Contact form types
export interface ContactRequest {
  fullName: string;
  email: string;
  message: string;
  sendTo: string;
  subject?: string;
}

export interface ContactResponse {
  success: boolean;
  message: string;
}

// Contact API - public endpoint, no authentication required
export const sendContactMessage = async (
  data: ContactRequest,
): Promise<ContactResponse> => {
  const response = await axios.post<ContactResponse>(
    "https://apihq.store/v1/contact",
    data,
  );
  return response.data;
};

// Admin API - requires admin authentication
export const adminAPI = {
  // Payout details waiting for a Paystack subaccount
  getPayouts: () => api.get<{ mode: "test" | "live"; items: AdminPayout[] }>("/v1/admin/payouts"),
  approvePayout: (userId: string, data: { request_id: string; subaccount_code: string; confirmed: boolean }) =>
    api.post(`/v1/admin/payouts/${userId}/approve`, data),
  markPayoutNeedsFixing: (userId: string, request_id: string, reason: string) =>
    api.post(`/v1/admin/payouts/${userId}/needs-fixing`, { request_id, reason }),
  switchOffPayout: (userId: string, reason?: string) => api.post(`/v1/admin/payouts/${userId}/off`, { reason }),

  // Users
  getUsers: (params?: AdminUserListParams) =>
    api.get<AdminUserListResponse>("/v1/admin/users", { params }),

  getUser: (userId: string) => api.get<AdminUser>(`/v1/admin/users/${userId}`),

  updateUser: (userId: string, data: AdminUserUpdate) =>
    api.patch<AdminUser>(`/v1/admin/users/${userId}`, data),

  deleteUser: (userId: string) => api.delete(`/v1/admin/users/${userId}`),

  // Grant or revoke Pro for several users (up to 200) by id or email
  bulkSetPro: (data: BulkProRequest) =>
    api.post<BulkProResponse>("/v1/admin/users/bulk-pro", data),

  // User Invoices
  getUserInvoices: (
    userId: string,
    params?: {
      status?: string;
      limit?: number;
      skip?: number;
      sort_by?: string;
      sort_order?: 1 | -1;
    },
  ) =>
    api.get<AdminUserInvoicesResponse>(`/v1/admin/users/${userId}/invoices`, {
      params,
    }),
};
