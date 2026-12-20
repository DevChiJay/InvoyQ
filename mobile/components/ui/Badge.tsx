import {
  View,
  StyleSheet,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon, type IconName } from '@/components/ui/Icon';
import { useTheme } from '@/hooks/useTheme';
import { radius, space, type } from '@/constants/theme';

interface BadgeProps {
  label: string;
  variant?: 'default' | 'success' | 'warning' | 'error' | 'info';
  size?: 'sm' | 'md';
  /** Leading 6px dot in the status colour (v1.4 status chips). Defaults on for status variants. */
  dot?: boolean;
  /** Leading icon in place of the dot, e.g. the warning triangle on "Low stock". */
  icon?: IconName;
}

/** v1.4 status chip: 24px pill, soft fill, text-safe colour, optional dot. */
export function Badge({ label, variant = 'default', size = 'md', dot, icon }: BadgeProps) {
  const { colors } = useTheme();

  // Text uses the `*Text` tokens: the plain status colours are too light on
  // their tinted backgrounds to meet WCAG AA.
  const getVariantColors = () => {
    switch (variant) {
      case 'success':
        return { bg: colors.successSoft, text: colors.successFg, dot: colors.success };
      case 'warning':
        return { bg: colors.warningSoft, text: colors.warningFg, dot: colors.warning };
      case 'error':
        return { bg: colors.dangerSoft, text: colors.dangerFg, dot: colors.danger };
      case 'info':
        return { bg: colors.infoSoft, text: colors.infoFg, dot: colors.info };
      default:
        return { bg: colors.surfaceSunken, text: colors.fgMuted, dot: colors.fgSubtle };
    }
  };

  const variantColors = getVariantColors();

  return (
    <View
      style={[
        styles.badge,
        { backgroundColor: variantColors.bg },
        size === 'sm' && styles.badgeSm,
      ]}
    >
      {icon ? (
        <Icon name={icon} size={14} color={variantColors.text} />
      ) : (dot ?? variant !== 'default') && (
        <View style={[styles.dot, { backgroundColor: variantColors.dot }]} />
      )}
      <Text
        style={[
          styles.text,
          { color: variantColors.text },
          size === 'sm' && styles.textSm,
        ]}
        maxFontSizeMultiplier={1.3}
      >
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space['1'],
    minHeight: 24,
    paddingHorizontal: space['2'],
    borderRadius: radius.full,
    alignSelf: 'flex-start',
  },
  badgeSm: {
    minHeight: 20,
    paddingHorizontal: space['1'] + 2,
  },
  dot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  text: {
    ...type.caption,
    fontFamily: type.label.fontFamily,
  },
  textSm: {
    fontSize: 12,
    lineHeight: 16,
  },
});
