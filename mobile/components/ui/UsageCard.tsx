import {
  View,
  StyleSheet,
  StyleProp,
  ViewStyle,
} from "react-native";
import { Text } from "@/components/ui/Text";
import { useTheme } from "@/hooks/useTheme";
import { useUsage } from "@/hooks/useUsage";
import { Card } from "./Card";
import { ProgressBar } from "./ProgressBar";
import { Spacing } from "@/constants/colors";
import { Typography } from "@/constants/typography";
import type { UsageCounter } from "@/types/usage";

type UsageCardProps = {
  style?: StyleProp<ViewStyle>;
};

/** "1 Dec" from an ISO timestamp; empty string if it can't be parsed. */
function formatResetDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

type UsageRowProps = {
  label: string;
  counter: UsageCounter;
  /** Pro shows "Unlimited" for a counter without a limit; Free hides it. */
  showUnlimited?: boolean;
};

function UsageRow({ label, counter, showUnlimited = false }: UsageRowProps) {
  const { colors } = useTheme();
  const { used, limit } = counter;
  if (limit === null) {
    if (!showUnlimited) return null;
    return (
      <View
        style={styles.row}
        accessible
        accessibilityLabel={`${label}: unlimited`}
      >
        <View style={styles.rowHeader}>
          <Text style={[styles.rowLabel, { color: colors.textSecondary }]}>
            {label}
          </Text>
          <Text style={[styles.rowValue, { color: colors.text }]}>Unlimited</Text>
        </View>
      </View>
    );
  }

  const percent = limit > 0 ? (used / limit) * 100 : 100;
  const atLimit = used >= limit;
  const barColor = atLimit
    ? colors.error
    : percent >= 80
      ? colors.warning
      : colors.primary;
  const valueColor = atLimit
    ? colors.errorText
    : percent >= 80
      ? colors.warningText
      : colors.text;

  return (
    <View
      style={styles.row}
      accessible
      accessibilityLabel={`${label}: ${used} of ${limit} used this month`}
    >
      <View style={styles.rowHeader}>
        <Text style={[styles.rowLabel, { color: colors.textSecondary }]}>
          {label}
        </Text>
        <Text style={[styles.rowValue, { color: valueColor }]}>
          {used} / {limit}
        </Text>
      </View>
      <ProgressBar progress={percent} color={barColor} height={8} />
    </View>
  );
}

/**
 * This month's usage: the Free allowance, or for Pro the raised limits ("Unlimited" when a
 * counter has none). Renders nothing while loading or on error. Never shows prices or upgrade text.
 */
export function UsageCard({ style }: UsageCardProps) {
  const { colors } = useTheme();
  const { data } = useUsage();

  if (!data) return null;
  const isPro = data.plan === "pro";
  // Free always has limits; if both are somehow absent there is nothing to show.
  if (
    !isPro &&
    data.invoices.limit === null &&
    data.extractions.limit === null
  ) {
    return null;
  }

  const resets = formatResetDate(data.resets_at);

  return (
    <Card variant="elevated" style={style}>
      <Text style={[styles.title, { color: colors.text }]}>
        {isPro ? "Pro plan" : "Free plan usage"}
      </Text>
      <UsageRow
        label="Invoices"
        counter={data.invoices}
        showUnlimited={isPro}
      />
      <UsageRow
        label="AI extractions"
        counter={data.extractions}
        showUnlimited={isPro}
      />
      {resets ? (
        <Text style={[styles.footer, { color: colors.textTertiary }]}>
          Resets on {resets}
        </Text>
      ) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  title: {
    fontSize: Typography.sizes.md,
    fontWeight: Typography.weights.semibold,
    marginBottom: Spacing.md,
  },
  row: {
    marginBottom: Spacing.md,
  },
  rowHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "baseline",
    marginBottom: Spacing.xs + 2,
  },
  rowLabel: {
    fontSize: Typography.sizes.sm,
  },
  rowValue: {
    fontSize: Typography.sizes.sm,
    fontWeight: Typography.weights.semibold,
  },
  footer: {
    fontSize: Typography.sizes.xs,
  },
});
