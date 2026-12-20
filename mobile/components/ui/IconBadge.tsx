import { View, StyleSheet } from 'react-native';
import { Icon, type IconName } from "@/components/ui/Icon";
import { useTheme } from '@/hooks/useTheme';
import { BorderRadius } from '@/constants/colors';

interface IconBadgeProps {
  icon: IconName;
  backgroundColor?: string;
  iconColor?: string;
  size?: number;
}

export function IconBadge({
  icon,
  backgroundColor,
  iconColor,
  size = 40,
}: IconBadgeProps) {
  const { colors } = useTheme();
  const bgColor = backgroundColor || colors.primaryLight + '20';
  const color = iconColor || colors.primary;

  return (
    <View
      style={[
        styles.container,
        {
          width: size,
          height: size,
          backgroundColor: bgColor,
        },
      ]}
    >
      <Icon name={icon} size={size * 0.5} color={color} />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    borderRadius: BorderRadius.md,
    justifyContent: 'center',
    alignItems: 'center',
  },
});
