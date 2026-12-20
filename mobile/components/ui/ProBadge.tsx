import {
  View,
  StyleSheet,
} from "react-native";
import { Text } from "@/components/ui/Text";
import { useTheme } from "@/hooks/useTheme";
import { BorderRadius, Spacing } from "@/constants/colors";
import { Typography } from "@/constants/typography";

/** Small "Pro" pill for the account header. Only render it for an active Pro account. */
export function ProBadge() {
  const { colors } = useTheme();
  return (
    <View
      style={[styles.badge, { backgroundColor: colors.primarySoft }]}
      accessible
      accessibilityLabel="Pro plan"
    >
      <Text
        style={[styles.text, { color: colors.primaryText }]}
        maxFontSizeMultiplier={1.3}
      >
        PRO
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    paddingHorizontal: Spacing.sm,
    paddingVertical: 2,
    borderRadius: BorderRadius.sm,
    alignSelf: "flex-start",
  },
  text: {
    fontSize: Typography.sizes.xs,
    fontWeight: Typography.weights.bold,
    letterSpacing: 0.5,
  },
});
