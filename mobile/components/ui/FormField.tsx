import React from 'react';
import {
  View,
  StyleSheet,
  ViewStyle,
} from 'react-native';
import { Text } from '@/components/ui/Text';
import { Icon } from '@/components/ui/Icon';
import { useTheme } from '@/hooks/useTheme';
import { iconSize, space, type } from '@/constants/theme';

interface FormFieldProps {
  label: string;
  error?: string;
  /** Helper text under the control, hidden while an error shows */
  hint?: string;
  required?: boolean;
  children: React.ReactNode;
  style?: ViewStyle;
  /**
   * v1.4 AI markers beside the label: `ai` = the AI filled this field; `check` = it wasn't sure,
   * with `checkNote` explaining what to look at (shown under the control in warning text).
   * The control itself takes the matching `tone`.
   */
  marker?: 'ai' | 'check';
  checkNote?: string;
}

export function FormField({ label, error, hint, required, children, style, marker, checkNote }: FormFieldProps) {
  const { colors } = useTheme();

  // Screen readers have no `htmlFor`: pass the visible label down to a single
  // child control (Input, TextArea, ...) unless it already names itself.
  // Fragments can't take props, so only real elements are cloned.
  const control =
    React.isValidElement<{ accessibilityLabel?: string; accessibilityHint?: string }>(children) &&
    children.type !== React.Fragment &&
    !children.props.accessibilityLabel
      ? React.cloneElement(children, {
          accessibilityLabel: required ? `${label}, required` : label,
          ...(error ? { accessibilityHint: error } : null),
        })
      : children;

  return (
    <View style={[styles.container, style]}>
      <View style={styles.labelRow}>
        <Text style={[styles.label, { color: colors.fg }]} maxFontSizeMultiplier={1.4}>
          {label}
          {required && (
            <Text style={[styles.label, { color: colors.dangerFg }]}> *</Text>
          )}
        </Text>
        {marker === 'ai' && (
          <View style={styles.marker} accessibilityLabel="Filled by AI">
            <Icon name="sparkles" size={iconSize.xs} color={colors.aiMark} />
            <Text style={[styles.markerText, { color: colors.aiMark }]}>AI</Text>
          </View>
        )}
        {marker === 'check' && (
          <View style={styles.marker} accessibilityLabel="Check this">
            <Icon name="alert-circle" size={iconSize.xs} color={colors.warning} />
            <Text style={[styles.markerText, { color: colors.warningFg }]}>Check this</Text>
          </View>
        )}
      </View>
      {control}
      {!error && marker === 'check' && checkNote && (
        <Text style={[styles.hint, { color: colors.warningFg }]}>{checkNote}</Text>
      )}
      {error && (
        <Text
          style={[styles.error, { color: colors.dangerFg }]}
          accessibilityLiveRegion="polite"
        >
          {error}
        </Text>
      )}
      {!error && !(marker === 'check' && checkNote) && hint && (
        <Text style={[styles.hint, { color: colors.fgSubtle }]}>{hint}</Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    marginBottom: space['4'],
  },
  labelRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space['2'],
    marginBottom: space['2'],
  },
  label: {
    ...type.label,
    flexShrink: 1,
  },
  marker: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space['1'],
  },
  markerText: {
    ...type.caption,
    fontFamily: type.label.fontFamily,
  },
  error: {
    ...type.small,
    marginTop: space['1'],
  },
  hint: {
    ...type.small,
    marginTop: space['1'],
  },
});
