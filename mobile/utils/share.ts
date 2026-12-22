import type { InvoiceOut } from "@/types/invoice";
import { formatCurrency, formatDate } from "./formatters";

// Keep the wording in step with frontend/src/lib/share.ts.

/** Digits only, international format (0803 123 4567 -> 2348031234567), or null when too short. */
export function toWhatsAppNumber(phone: string | null | undefined): string | null {
  if (!phone) return null;
  let digits = phone.replace(/\D/g, "");
  if (digits.startsWith("00")) digits = digits.slice(2);
  else if (digits.length === 11 && digits.startsWith("0")) digits = `234${digits.slice(1)}`;
  return digits.length >= 10 ? digits : null;
}

export function invoiceShareText(invoice: InvoiceOut): string {
  const money = (amount: string | null) => formatCurrency(amount || "0", invoice.currency);
  const business =
    invoice.user_business_info?.company_name || invoice.user_business_info?.full_name;
  const lines = [
    `Hi${invoice.client?.name ? ` ${invoice.client.name}` : ""},`,
    "",
    `Here is invoice ${invoice.number ?? ""} for ${money(invoice.total)}${
      invoice.due_date ? `, due ${formatDate(invoice.due_date, "d MMM yyyy")}` : ""
    }.`,
  ];
  if (invoice.items.length) {
    lines.push("");
    for (const item of invoice.items) {
      lines.push(`• ${item.description} × ${Number(item.quantity)}: ${money(item.amount)}`);
    }
  }
  if (invoice.notes) lines.push("", invoice.notes);
  if (invoice.pay_url) lines.push("", `Pay securely here: ${invoice.pay_url}`);
  else if (invoice.payment_link) lines.push("", `Pay here: ${invoice.payment_link}`);
  lines.push("", "Thank you!");
  if (business) lines.push(business);
  return lines.join("\n");
}

/** Opens WhatsApp with the summary, addressed to the client when their number is known. */
export function whatsAppShareUrl(invoice: InvoiceOut): string {
  const number = toWhatsAppNumber(invoice.client?.phone);
  return `https://wa.me/${number ?? ""}?text=${encodeURIComponent(invoiceShareText(invoice))}`;
}
