import { apiClient } from "./client";
import {
  InvoiceAction,
  InvoiceOut,
  InvoiceCreate,
  InvoiceUpdate,
  InvoiceListParams,
  InvoiceListResponse,
  InvoiceStatsResponse,
  InvoiceStatsParams,
} from "@/types/invoice";

export const invoicesApi = {
  list: async (
    params: InvoiceListParams = {},
  ): Promise<InvoiceListResponse> => {
    const response = await apiClient.get("/invoices", { params });
    return response.data;
  },

  get: async (id: string): Promise<InvoiceOut> => {
    const response = await apiClient.get(`/invoices/${id}`);
    return response.data;
  },

  create: async (data: InvoiceCreate): Promise<InvoiceOut> => {
    const response = await apiClient.post("/invoices", data);
    return response.data;
  },

  update: async (id: string, data: InvoiceUpdate): Promise<InvoiceOut> => {
    const response = await apiClient.put(`/invoices/${id}`, data);
    return response.data;
  },

  delete: async (id: string): Promise<void> => {
    await apiClient.delete(`/invoices/${id}`);
  },

  changeStatus: async (id: string, action: InvoiceAction): Promise<InvoiceOut> => {
    const response = await apiClient.post(`/invoices/${id}/status`, { action });
    return response.data;
  },

  downloadPDF: async (id: string): Promise<Blob> => {
    const response = await apiClient.get(`/invoices/${id}/pdf`, {
      responseType: "blob",
    });
    return response.data;
  },

  sendEmail: async (
    id: string,
    email: string,
  ): Promise<{ message: string }> => {
    const response = await apiClient.post(`/invoices/${id}/send`, { email });
    return response.data;
  },

  getStats: async (
    params: InvoiceStatsParams = {},
  ): Promise<InvoiceStatsResponse> => {
    const response = await apiClient.get("/invoices/stats", { params });
    return response.data;
  },
};
