import { View, StyleSheet, StyleProp, ViewStyle } from 'react-native';
import { useTheme } from '@/hooks/useTheme';
import { radius, shadows, space } from '@/constants/theme';

interface CardProps {
  children: React.ReactNode;
  variant?: 'elevated' | 'outlined' | 'flat';
  style?: StyleProp<ViewStyle>;
}

/**
 * v1.4 card: surface, 14px radius, 16px padding. Elevated cards carry a line border as well as
 * shadow-1, so they hold up in bright sunlight (and on dark, where shadows vanish).
 */
export function Card({ children, variant = 'elevated', style }: CardProps) {
  const { colors, isDark } = useTheme();
  const shadow = isDark ? shadows.dark.shadow1 : shadows.light.shadow1;

  return (
    <View
      style={[
        styles.card,
        { backgroundColor: colors.surface },
        variant !== 'flat' && { borderWidth: 1, borderColor: colors.line },
        variant === 'elevated' && shadow,
        style,
      ]}
    >
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: radius.lg,
    padding: space['4'],
  },
});
