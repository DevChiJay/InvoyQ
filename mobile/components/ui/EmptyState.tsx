import React from 'react';
import {
  View,
  StyleSheet,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon, type IconName } from "@/components/ui/Icon";
import { useTheme } from '@/hooks/useTheme';
import { Button } from './Button';
import { space, type } from '@/constants/theme';

interface EmptyStateProps {
  icon: IconName;
  title?: string;
  /** Supporting text. `description` is accepted as an alias. */
  message?: string;
  description?: string;
  actionLabel?: string;
  onAction?: () => void;
}

export function EmptyState({
  icon,
  title,
  message,
  description,
  actionLabel,
  onAction,
}: EmptyStateProps) {
  const { colors } = useTheme();

  return (
    <View style={styles.container}>
      <View style={[styles.iconContainer, { backgroundColor: colors.accentSoft }]}>
        <Icon name={icon} size={32} color={colors.accentFg} />
      </View>
      {title && (
        <Text
          style={[styles.title, { color: colors.fg }]}
          accessibilityRole="header"
        >
          {title}
        </Text>
      )}
      {(message ?? description) && (
        <Text style={[styles.message, { color: colors.fgMuted }]}>
          {message ?? description}
        </Text>
      )}
      {actionLabel && onAction && (
        <Button
          title={actionLabel}
          onPress={onAction}
          variant="primary"
          style={styles.button}
        />
      )}
    </View>
  );
}

// v1.4: 64px accent-soft circle, h2 title, muted body, 12px rhythm.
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
  button: {
    minWidth: 150,
    marginTop: space['3'],
  },
});
