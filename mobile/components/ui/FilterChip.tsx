import React from 'react';
import {
  TouchableOpacity,
  StyleSheet,
  View,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon, type IconName } from "@/components/ui/Icon";
import { useTheme } from '@/hooks/useTheme';
import { radius, space, type } from '@/constants/theme';

interface FilterChipProps {
  label: string;
  selected: boolean;
  onPress: () => void;
  icon?: IconName;
  count?: number;
}

export function FilterChip({ label, selected, onPress, icon, count }: FilterChipProps) {
  const { colors } = useTheme();
  const contentColor = selected ? colors.onAccent : colors.fg;

  return (
    <TouchableOpacity
      style={[
        styles.chip,
        {
          backgroundColor: selected ? colors.accent : colors.surface,
          borderColor: selected ? colors.accent : colors.lineStrong,
        },
      ]}
      onPress={onPress}
      activeOpacity={0.7}
      // 40px pill, 48pt tap height.
      hitSlop={{ top: 4, bottom: 4, left: 0, right: 0 }}
      accessibilityRole="button"
      accessibilityLabel={count !== undefined ? `${label}, ${count}` : label}
      accessibilityState={{ selected }}
    >
      {icon && (
        <Icon name={icon} size={16} color={contentColor} style={styles.icon} />
      )}
      <Text style={[styles.label, { color: contentColor }]} maxFontSizeMultiplier={1.3}>
        {label}
      </Text>
      {count !== undefined && (
        <View
          style={[
            styles.countBadge,
            {
              backgroundColor: selected ? 'rgba(255,255,255,0.25)' : colors.accentSoft,
            },
          ]}
        >
          <Text
            style={[
              styles.countText,
              { color: selected ? colors.onAccent : colors.accentFg },
            ]}
            maxFontSizeMultiplier={1.3}
          >
            {count}
          </Text>
        </View>
      )}
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 40,
    paddingHorizontal: space['4'],
    borderRadius: radius.full,
    borderWidth: 1,
    marginRight: space['2'],
  },
  icon: {
    marginRight: space['2'],
  },
  label: {
    ...type.label,
  },
  countBadge: {
    marginLeft: space['2'],
    paddingHorizontal: 6,
    paddingVertical: 1,
    borderRadius: radius.full,
    minWidth: 20,
    alignItems: 'center',
  },
  countText: {
    ...type.caption,
    fontFamily: type.label.fontFamily,
  },
});
