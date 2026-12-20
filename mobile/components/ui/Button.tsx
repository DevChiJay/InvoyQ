import React from 'react';
import {
  Pressable,
  StyleSheet,
  ActivityIndicator,
  StyleProp,
  ViewStyle,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { useTheme } from '@/hooks/useTheme';
import { radius, size as sizes, space, type } from '@/constants/theme';

interface ButtonProps {
  title: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'outline' | 'ghost';
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
  /** Optional leading icon, rendered before the title. */
  icon?: React.ReactNode;
  /** Alias of `icon`. */
  leftIcon?: React.ReactNode;
}

/**
 * v1.4 button. primary: accent fill. outline: 1.5px accent border on surface (secondary actions
 * such as Cancel or Extract with AI). secondary: surface with the strong line border. ghost: text.
 * Heights: 48 (sm, md) or 56 (lg, full-width footer actions); never below the 48pt tap target.
 */
export function Button({
  title,
  onPress,
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  style,
  accessibilityLabel,
  icon: iconProp,
  leftIcon,
}: ButtonProps) {
  const { colors } = useTheme();
  const icon = iconProp ?? leftIcon;
  const isDisabled = disabled || loading;

  const variantStyle = (pressed: boolean): ViewStyle => {
    if (isDisabled && variant === 'primary') {
      return { backgroundColor: colors.surfaceSunken, borderColor: colors.surfaceSunken };
    }
    switch (variant) {
      case 'primary':
        return {
          backgroundColor: pressed ? colors.accentPressed : colors.accent,
          borderColor: pressed ? colors.accentPressed : colors.accent,
        };
      case 'secondary':
        return {
          backgroundColor: pressed ? colors.surfaceSunken : colors.surface,
          borderColor: colors.lineStrong,
        };
      case 'outline':
        return {
          backgroundColor: pressed ? colors.accentSoft : colors.surface,
          borderColor: colors.accent,
          borderWidth: 1.5,
        };
      case 'ghost':
        return {
          backgroundColor: pressed ? colors.accentSoft : 'transparent',
          borderColor: 'transparent',
        };
    }
  };

  const textColor = (() => {
    if (isDisabled && variant === 'primary') return colors.fgDisabled;
    if (variant === 'primary') return colors.onAccent;
    if (variant === 'outline' || variant === 'ghost') return colors.accentFg;
    return colors.fg;
  })();

  const height = size === 'lg' ? sizes.controlLg : sizes.controlMd;

  return (
    <Pressable
      onPress={onPress}
      disabled={isDisabled}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      style={({ pressed }) => [
        styles.button,
        { minHeight: height, paddingHorizontal: size === 'sm' ? space['4'] : space['5'] },
        variantStyle(pressed),
        isDisabled && variant !== 'primary' && styles.disabled,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={textColor} />
      ) : (
        <>
          {icon}
          <Text
            style={[styles.text, { color: textColor }, icon ? styles.textWithIcon : null]}
            maxFontSizeMultiplier={1.4}
            numberOfLines={2}
          >
            {title}
          </Text>
        </>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    borderRadius: radius.md,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row',
    paddingVertical: space['2'],
  },
  text: {
    ...type.label,
    textAlign: 'center',
  },
  textWithIcon: {
    marginLeft: space['2'],
  },
  disabled: {
    opacity: 0.5,
  },
});
