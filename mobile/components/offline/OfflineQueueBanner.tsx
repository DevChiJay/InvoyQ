import { View, StyleSheet } from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon } from '@/components/ui/Icon';
import { useTheme } from '@/hooks/useTheme';
import { FEATURES } from '@/constants/config';
import { space, type } from '@/constants/theme';

type OfflineQueueBannerProps = {
  /** Invoices saved on this phone and waiting to send. */
  waitingCount: number;
  /** Show the banner (the caller decides, e.g. from NetInfo). */
  offline: boolean;
};

/**
 * v1.4 offline banner for list screens (design: mobile/Invoices-Offline): inverse colours,
 * sits under the header. Not wired to anything yet and hidden behind `FEATURES.offlineQueue`;
 * the offline queue that would feed `waitingCount` is a separate build.
 */
export function OfflineQueueBanner({ waitingCount, offline }: OfflineQueueBannerProps) {
  const { colors } = useTheme();
  if (!FEATURES.offlineQueue || !offline) return null;

  return (
    <View
      accessibilityRole="alert"
      accessibilityLiveRegion="polite"
      style={[styles.banner, { backgroundColor: colors.fg }]}
    >
      <Icon name="cloud-offline-outline" size={20} color={colors.surface} />
      <View style={styles.text}>
        <Text style={[styles.title, { color: colors.surface }]}>
          You&apos;re offline. Invoices will send when you&apos;re back.
        </Text>
        {waitingCount > 0 && (
          <Text style={[styles.detail, { color: colors.surface }]}>
            {waitingCount} {waitingCount === 1 ? 'invoice' : 'invoices'} waiting
          </Text>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: space['3'],
    paddingVertical: space['3'],
    paddingHorizontal: space['4'],
  },
  text: {
    flex: 1,
    gap: space['1'],
  },
  title: {
    ...type.label,
  },
  detail: {
    ...type.small,
  },
});
