import React from 'react';
import {
  View,
  StyleSheet,
  TouchableOpacity,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon } from "@/components/ui/Icon";
import { useTheme } from '@/hooks/useTheme';
import { MIN_TOUCH_TARGET } from '@/constants/colors';
import { radius, space, type } from '@/constants/theme';

interface ErrorStateProps {
  title?: string;
  message?: string;
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title = 'Something went wrong',
  message = 'We encountered an error while loading this content.',
  onRetry,
  retryLabel = 'Try Again',
}: ErrorStateProps) {
  const { colors } = useTheme();

  return (
    <View style={styles.container}>
      <View style={[styles.iconContainer, { backgroundColor: colors.dangerSoft }]}>
        <Icon name="alert-circle-outline" size={32} color={colors.danger} />
      </View>
      
      <Text style={[styles.title, { color: colors.fg }]} accessibilityRole="header">{title}</Text>
      <Text style={[styles.message, { color: colors.fgMuted }]}>{message}</Text>

      {onRetry && (
        <TouchableOpacity
          style={[styles.retryButton, { backgroundColor: colors.accent }]}
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel={retryLabel}
        >
          <Icon name="refresh-outline" size={20} color={colors.onAccent} />
          <Text style={[styles.retryText, { color: colors.onAccent }]}>{retryLabel}</Text>
        </TouchableOpacity>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: space['12'],
    paddingHorizontal: space['4'],
    gap: space['3'],
  },
  iconContainer: {
    width: 64,
    height: 64,
    borderRadius: 32,
    justifyContent: 'center',
    alignItems: 'center',
  },
  title: {
    ...type.h2,
    textAlign: 'center',
  },
  message: {
    ...type.body,
    textAlign: 'center',
    maxWidth: 320,
  },
  retryButton: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: space['3'],
    paddingHorizontal: space['5'],
    borderRadius: radius.md,
    minHeight: MIN_TOUCH_TARGET,
    gap: space['2'],
  },
  retryText: {
    ...type.label,
  },
});
