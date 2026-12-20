import React, { useState, useMemo } from "react";
import {
  View,
  TouchableOpacity,
  Modal,
  FlatList,
  StyleSheet,
  ScrollView,
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
} from "react-native";
import { Text } from "@/components/ui/Text";
import { Icon, type IconName } from "@/components/ui/Icon";
import { useTheme } from "@/hooks/useTheme";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useDebounce } from "@/hooks/useDebounce";
import { SearchBar } from "./SearchBar";
import { HIT_SLOP } from "@/constants/colors";
import { radius, shadows, space, type } from "@/constants/theme";
import { fieldToneStyle, type FieldTone } from "./fieldTone";

export interface SelectOption {
  label: string;
  value: string;
  icon?: IconName;
}

interface SelectProps {
  value?: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  error?: boolean;
  searchable?: boolean;
  searchPlaceholder?: string;
  /** Called with the raw search query (debounced). Use for server-side filtering. When provided, client-side filtering is skipped. */
  onSearchChange?: (query: string) => void;
  /** Show a loading indicator in the options list (e.g. while fetching server-side results) */
  loading?: boolean;
  /** AI-filled or "check this" styling (see fieldTone.ts). */
  tone?: FieldTone;
}

export function Select({
  value,
  onChange,
  options,
  placeholder,
  error,
  searchable = false,
  searchPlaceholder = "Search...",
  onSearchChange,
  loading = false,
  tone,
}: SelectProps) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [modalVisible, setModalVisible] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const debouncedSearch = useDebounce(searchQuery, 300);

  const selectedOption = options.find((opt) => opt.value === value);

  // Notify parent for server-side filtering; skip client-side filter when callback is provided
  React.useEffect(() => {
    if (onSearchChange) {
      onSearchChange(debouncedSearch);
    }
  }, [debouncedSearch, onSearchChange]);

  // Filter options based on search query (only when no server-side handler)
  const filteredOptions = useMemo(() => {
    if (!searchable || !debouncedSearch || onSearchChange) return options;
    const query = debouncedSearch.toLowerCase();
    return options.filter((option) =>
      option.label.toLowerCase().includes(query),
    );
  }, [options, debouncedSearch, searchable, onSearchChange]);

  // Reset search when modal closes
  const handleModalClose = () => {
    setModalVisible(false);
    setSearchQuery("");
    if (onSearchChange) onSearchChange("");
  };

  return (
    <>
      <TouchableOpacity
        style={[styles.select, fieldToneStyle(colors, { tone, error })]}
        onPress={() => setModalVisible(true)}
        accessibilityRole="button"
        accessibilityLabel={`${placeholder || "Select an option"}${selectedOption ? `, ${selectedOption.label}` : ""}`}
        accessibilityHint="Opens a list of options"
      >
        <View style={styles.selectContent}>
          {selectedOption?.icon && (
            <Icon
              name={selectedOption.icon}
              size={20}
              color={colors.text}
              style={styles.icon}
            />
          )}
          <Text
            style={[
              styles.selectText,
              {
                color: selectedOption ? colors.fg : colors.fgSubtle,
              },
            ]}
          >
            {selectedOption?.label || placeholder || "Select an option"}
          </Text>
        </View>
        <Icon name="chevron-down" size={20} color={colors.fgMuted} />
      </TouchableOpacity>

      <Modal
        visible={modalVisible}
        transparent
        animationType="slide"
        onRequestClose={handleModalClose}
      >
        <KeyboardAvoidingView
          style={styles.modalOverlay}
          behavior={Platform.OS === "ios" ? "padding" : undefined}
        >
          <View
            style={[
              styles.modalContent,
              { backgroundColor: colors.surface, paddingBottom: insets.bottom },
              shadows.light.shadow3,
            ]}
          >
            <View
              style={[styles.modalHeader, { borderBottomColor: colors.border }]}
            >
              <Text style={[styles.modalTitle, { color: colors.text }]}>
                {placeholder || "Select an option"}
              </Text>
              <TouchableOpacity
                onPress={handleModalClose}
                hitSlop={HIT_SLOP}
                accessibilityRole="button"
                accessibilityLabel="Close"
              >
                <Icon name="close" size={24} color={colors.text} />
              </TouchableOpacity>
            </View>

            {searchable && (
              <View style={styles.searchContainer}>
                <SearchBar
                  value={searchQuery}
                  onChangeText={setSearchQuery}
                  placeholder={searchPlaceholder}
                />
              </View>
            )}

            {loading && (
              <ActivityIndicator
                color={colors.primaryText}
                style={{ marginVertical: 8 }}
              />
            )}

            <FlatList
              data={filteredOptions}
              keyExtractor={(item) => item.value}
              style={styles.optionsList}
              renderItem={({ item: option }) => (
                <TouchableOpacity
                  accessibilityRole="button"
                  accessibilityLabel={option.label}
                  accessibilityState={{ selected: option.value === value }}
                  style={[
                    styles.option,
                    {
                      backgroundColor:
                        option.value === value
                          ? colors.primarySoft
                          : "transparent",
                    },
                  ]}
                  onPress={() => {
                    onChange(option.value);
                    handleModalClose();
                  }}
                >
                  {option.icon && (
                    <Icon
                      name={option.icon}
                      size={20}
                      color={
                        option.value === value ? colors.primaryText : colors.text
                      }
                      style={styles.icon}
                    />
                  )}
                  <Text
                    style={[
                      styles.optionText,
                      {
                        color:
                          option.value === value ? colors.primaryText : colors.text,
                        fontWeight: option.value === value ? "600" : "400",
                      },
                    ]}
                  >
                    {option.label}
                  </Text>
                  {option.value === value && (
                    <Icon
                      name="checkmark"
                      size={20}
                      color={colors.primaryText}
                    />
                  )}
                </TouchableOpacity>
              )}
            />
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  select: {
    minHeight: 48,
    paddingVertical: space['2'],
    borderRadius: radius.md,
    paddingLeft: space['4'],
    paddingRight: space['3'],
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  selectContent: {
    flexDirection: "row",
    alignItems: "center",
    flex: 1,
  },
  selectText: {
    ...type.body,
    flexShrink: 1,
  },
  icon: {
    marginRight: 8,
  },
  modalOverlay: {
    flex: 1,
    // Scrim: the overlay token (light value; the sheet reads fine over it in dark too).
    backgroundColor: "rgba(17, 23, 34, 0.48)",
    justifyContent: "flex-end",
  },
  modalContent: {
    borderTopLeftRadius: radius.xl,
    borderTopRightRadius: radius.xl,
    maxHeight: "80%",
    minHeight: 200,
  },
  modalHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    padding: 16,
    borderBottomWidth: 1,
  },
  modalTitle: {
    ...type.h2,
  },
  searchContainer: {
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  optionsList: {
    maxHeight: 400,
  },
  option: {
    flexDirection: "row",
    alignItems: "center",
    minHeight: 48,
    padding: space['3'],
    borderRadius: radius.md,
    marginHorizontal: space['2'],
    marginVertical: 2,
  },
  optionText: {
    ...type.body,
    flex: 1,
  },
});
