import { View, StyleSheet } from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon } from '@/components/ui/Icon';
import { useTheme } from '@/hooks/useTheme';
import { FEATURES } from '@/constants/config';
import { iconSize, radius, space, type } from '@/constants/theme';

/**
 * v1.4 "Saved on this phone" chip for an invoice card that hasn't reached the server yet
 * (design: mobile/Invoices-Offline). Dashed outline so it never reads as a status.
 * Hidden behind `FEATURES.offlineQueue`; not used anywhere yet.
 */
export function SyncBadge() {
  const { colors } = useTheme();
  if (!FEATURES.offlineQueue) return null;

  return (
    <View
      accessible
      accessibilityLabel="Saved on this phone, not sent yet"
      style={[styles.badge, { borderColor: colors.lineStrong, backgroundColor: colors.surface }]}
    >
      <Icon name="cloud-upload-outline" size={iconSize.xs} color={colors.fgMuted} />
      <Text style={[styles.text, { color: colors.fgMuted }]} maxFontSizeMultiplier={1.3}>
        Saved on this phone
      </Text>
    </View>
  );
}

/** The detail line under the dates on a waiting invoice card: "Sends when you're online". */
export function SyncPendingNote() {
  const { colors } = useTheme();
  if (!FEATURES.offlineQueue) return null;

  return (
    <View style={styles.note}>
      <Icon name="sync-outline" size={iconSize.sm} color={colors.fgMuted} />
      <Text style={[styles.noteText, { color: colors.fgMuted }]}>
        Sends when you&apos;re online
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: space['1'],
    minHeight: 24,
    paddingHorizontal: space['2'],
    borderRadius: radius.full,
    borderWidth: 1,
    borderStyle: 'dashed',
  },
  text: {
    ...type.caption,
  },
  note: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space['2'],
  },
  noteText: {
    ...type.small,
  },
});
