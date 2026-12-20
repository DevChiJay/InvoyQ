import {
  View,
  StyleSheet,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon } from "@/components/ui/Icon";
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useNetworkStatus } from '@/utils/offline';
import { useTheme } from '@/hooks/useTheme';
import { space, type } from '@/constants/theme';

export function OfflineBanner() {
  const { isOnline } = useNetworkStatus();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();

  if (isOnline) return null;

  return (
    <View
      accessibilityRole="alert"
      style={[
        styles.banner,
        {
          // v1.4: inverse colours, as the refreshed offline banner.
          backgroundColor: colors.fg,
          paddingTop: insets.top + space['3'],
        },
      ]}
    >
      <Icon name="cloud-offline-outline" size={20} color={colors.surface} />
      <Text style={[styles.text, { color: colors.surface }]}>
        You&apos;re offline. Changes will sync when you reconnect.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    paddingHorizontal: space['4'],
    paddingBottom: space['3'],
    alignItems: 'center',
    justifyContent: 'center',
    gap: space['3'],
  },
  text: {
    ...type.label,
    flexShrink: 1,
  },
});
