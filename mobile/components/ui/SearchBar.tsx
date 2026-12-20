import React from 'react';
import {
  View,
  TouchableOpacity,
  StyleSheet,
} from 'react-native';
import { TextInput } from '@/components/ui/Text';
import { Icon } from "@/components/ui/Icon";
import { useTheme } from '@/hooks/useTheme';
import { HIT_SLOP } from '@/constants/colors';
import { radius, space, type } from '@/constants/theme';

interface SearchBarProps {
  value: string;
  onChangeText: (text: string) => void;
  placeholder?: string;
  onClear?: () => void;
}

export function SearchBar({
  value,
  onChangeText,
  placeholder = 'Search...',
  onClear,
}: SearchBarProps) {
  const { colors } = useTheme();

  const handleClear = () => {
    onChangeText('');
    onClear?.();
  };

  return (
    <View
      style={[
        styles.container,
        {
          backgroundColor: colors.surface,
          borderColor: colors.lineStrong,
        },
      ]}
    >
      <Icon
        name="search-outline"
        size={20}
        color={colors.fgMuted}
        style={styles.searchIcon}
        accessibilityElementsHidden
        importantForAccessibility="no"
      />
      <TextInput
        value={value}
        onChangeText={onChangeText}
        placeholder={placeholder}
        placeholderTextColor={colors.fgSubtle}
        accessibilityLabel={placeholder.replace(/\.\.\.$/, '')}
        style={[styles.input, { color: colors.fg }]}
        returnKeyType="search"
        autoCorrect={false}
        autoCapitalize="none"
      />
      {value.length > 0 && (
        <TouchableOpacity
          onPress={handleClear}
          style={styles.clearButton}
          hitSlop={HIT_SLOP}
          accessibilityRole="button"
          accessibilityLabel="Clear search"
        >
          <Icon name="close-circle" size={20} color={colors.fgMuted} />
        </TouchableOpacity>
      )}
    </View>
  );
}

// v1.4: 56px search field (list screens), 10px radius, strong line border.
const styles = StyleSheet.create({
  container: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 56,
    borderWidth: 1,
    borderRadius: radius.md,
    paddingHorizontal: space['4'],
  },
  searchIcon: {
    marginRight: space['3'],
  },
  input: {
    ...type.body,
    flex: 1,
    paddingVertical: space['2'],
  },
  clearButton: {
    padding: space['1'],
  },
});
