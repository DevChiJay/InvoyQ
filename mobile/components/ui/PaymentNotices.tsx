import { StyleSheet, TouchableOpacity, View, type StyleProp, type ViewStyle } from "react-native";
import { router } from "expo-router";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { Text } from "@/components/ui/Text";
import { size, space, type } from "@/constants/theme";
import { useAppActive } from "@/hooks/useAppActive";
import { useDismissPaymentNotices, usePaymentNotices } from "@/hooks/usePayouts";
import { useTheme } from "@/hooks/useTheme";
import { formatCurrency } from "@/utils/formatters";

/** "Payment received" for online payments since the user last dismissed them. */
export function PaymentNotices({ style }: { style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  const { data: notices, refetch } = usePaymentNotices();
  const dismiss = useDismissPaymentNotices();
  useAppActive(() => void refetch());
  if (!notices?.length) return null;

  return (
    <Card
      variant="outlined"
      style={[{ backgroundColor: colors.successSoft, borderColor: colors.successLine }, style]}
    >
      <View style={styles.header}>
        <Icon name="checkmark-circle" size={20} color={colors.success} />
        <Text style={[styles.title, { color: colors.successFg }]} accessibilityRole="header">
          {notices.length === 1 ? "Payment received" : `${notices.length} payments received`}
        </Text>
      </View>
      {notices.slice(0, 3).map((n) => {
        const text = `${formatCurrency(n.amount, n.currency)} for invoice ${n.invoice_number}`;
        return (
          <TouchableOpacity
            key={n.reference}
            style={styles.row}
            disabled={!n.invoice_id}
            accessibilityRole={n.invoice_id ? "button" : "text"}
            accessibilityLabel={n.invoice_id ? `${text}. Open invoice` : text}
            onPress={() =>
              n.invoice_id &&
              router.push({
                pathname: "/invoices/[id]",
                params: { id: n.invoice_id, from: "dashboard" },
              })
            }
          >
            <Text style={[styles.rowText, { color: colors.fg }]}>{text}</Text>
            {n.invoice_id && <Icon name="chevron-forward" size={20} color={colors.fgMuted} />}
          </TouchableOpacity>
        );
      })}
      {notices.length > 3 && (
        <Text style={[styles.rowText, { color: colors.fgMuted }]}>and {notices.length - 3} more</Text>
      )}
      <Button
        title="Dismiss"
        variant="ghost"
        onPress={() => dismiss.mutate(notices.map((n) => n.reference))}
      />
    </Card>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: "row", alignItems: "center", gap: space["2"] },
  title: { ...type.h3 },
  row: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    minHeight: size.tapMin,
  },
  rowText: { ...type.body, flexShrink: 1 },
});
