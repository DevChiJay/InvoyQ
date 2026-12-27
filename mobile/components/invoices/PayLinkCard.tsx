import { useEffect, useRef, useState } from "react";
import { Linking, StyleSheet, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { router } from "expo-router";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { Text } from "@/components/ui/Text";
import { radius, space, type } from "@/constants/theme";
import { usePayouts } from "@/hooks/usePayouts";
import { useTheme } from "@/hooks/useTheme";
import type { InvoiceOut } from "@/types/invoice";
import { showError } from "@/utils/alerts";
import { formatCurrency, formatDate } from "@/utils/formatters";

/** Online payment state of an invoice: its pay link, when it was paid, or how to turn links on. */
export function PayLinkCard({
  invoice,
  onShare,
}: {
  invoice: InvoiceOut;
  /** Marks a draft as Sent, which turns its link on; null when that failed. */
  onShare: () => Promise<InvoiceOut | null>;
}) {
  const { colors } = useTheme();
  const { data: payouts } = usePayouts();
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  const copy = async (text: string) => {
    try {
      await Clipboard.setStringAsync(text);
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 2000);
    } catch {
      showError("Couldn't copy the link. Please try again.");
    }
  };

  if (
    invoice.status === "draft" &&
    payouts?.available &&
    payouts.status === "active" &&
    invoice.currency === "NGN"
  ) {
    const shareAndCopy = async () => {
      const shared = await onShare();
      if (!shared) return;
      if (shared.pay_url) await copy(shared.pay_url);
      else showError("This invoice can't be paid online.");
    };
    return (
      <Card style={styles.card}>
        <Text style={[styles.title, { color: colors.fg }]} accessibilityRole="header">
          Pay link
        </Text>
        <Text style={[styles.body, { color: colors.fgMuted }]}>
          It works once you share this invoice. Copying it marks the invoice as Sent.
        </Text>
        <Button
          title="Copy link"
          onPress={shareAndCopy}
          variant="outline"
          icon={<Icon name="link" size={20} color={colors.accentFg} />}
        />
      </Card>
    );
  }

  if (invoice.status === "paid") {
    if (!invoice.paid_at) return null;
    return (
      <Card
        variant="outlined"
        style={[
          styles.card,
          styles.paid,
          { backgroundColor: colors.successSoft, borderColor: colors.successLine },
        ]}
      >
        <Icon name="checkmark-circle" size={20} color={colors.success} />
        <Text style={[styles.paidText, { color: colors.successFg }]}>
          Paid on {formatDate(invoice.paid_at)}
        </Text>
      </Card>
    );
  }

  if (invoice.pay_url) {
    const url = invoice.pay_url;
    const partPaid = invoice.payment_state === "part_paid";
    const money = (amount?: string) => formatCurrency(amount ?? "0", invoice.currency);
    return (
      <Card style={styles.card}>
        <Text style={[styles.title, { color: colors.fg }]} accessibilityRole="header">
          {partPaid ? "Part-paid" : "Pay link"}
        </Text>
        <Text style={[styles.body, { color: colors.fgMuted }]}>
          {partPaid
            ? `${money(invoice.amount_paid)} received. ${money(invoice.balance_due)} still to pay.`
            : "Your client can pay this invoice online. The link is in the PDF, the email and the WhatsApp message too."}
        </Text>
        <Text
          style={[styles.url, { color: colors.fg, backgroundColor: colors.surfaceSunken }]}
          numberOfLines={1}
          selectable
        >
          {url}
        </Text>
        <View style={styles.actions}>
          <Button
            title={copied ? "Copied" : "Copy link"}
            onPress={() => copy(url)}
            variant="outline"
            style={styles.action}
            icon={<Icon name={copied ? "checkmark" : "link"} size={20} color={colors.accentFg} />}
          />
          <Button
            title="Open"
            onPress={() =>
              Linking.openURL(url).catch(() => showError("Couldn't open your browser."))
            }
            variant="secondary"
            style={styles.action}
            accessibilityLabel="Open the pay page in your browser"
          />
        </View>
      </Card>
    );
  }

  const canConnect =
    payouts?.available &&
    payouts.status === "not_set_up" &&
    invoice.currency === "NGN" &&
    invoice.status !== "cancelled";
  if (!canConnect) return null;
  return (
    <Card style={styles.card}>
      <Text style={[styles.title, { color: colors.fg }]} accessibilityRole="header">
        Let clients pay this invoice online
      </Text>
      <Text style={[styles.body, { color: colors.fgMuted }]}>
        Add your bank account once. Payments go straight to it.
      </Text>
      <Button title="Set up Get paid" onPress={() => router.push("/settings/get-paid")} />
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { marginBottom: space["4"], gap: space["3"] },
  paid: { flexDirection: "row", alignItems: "center" },
  paidText: { ...type.label },
  title: { ...type.h3 },
  body: { ...type.small },
  url: {
    ...type.small,
    paddingHorizontal: space["3"],
    paddingVertical: space["3"],
    borderRadius: radius.md,
    overflow: "hidden",
  },
  actions: { flexDirection: "row", gap: space["3"] },
  action: { flex: 1 },
});
