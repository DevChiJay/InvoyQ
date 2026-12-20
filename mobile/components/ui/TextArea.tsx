import React, { useState } from 'react';
import { StyleSheet, TextInputProps } from 'react-native';
import { TextInput } from '@/components/ui/Text';
import { useTheme } from '@/hooks/useTheme';
import { radius, space, type } from '@/constants/theme';
import { fieldToneStyle, type FieldTone } from './fieldTone';

interface TextAreaProps extends TextInputProps {
  error?: boolean;
  numberOfLines?: number;
  tone?: FieldTone;
}

export function TextArea({ error, tone, numberOfLines = 4, style, onFocus, onBlur, ...props }: TextAreaProps) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <TextInput
      accessibilityLabel={props.accessibilityLabel ?? props.placeholder}
      multiline
      numberOfLines={numberOfLines}
      textAlignVertical="top"
      onFocus={(e) => {
        setFocused(true);
        onFocus?.(e);
      }}
      onBlur={(e) => {
        setFocused(false);
        onBlur?.(e);
      }}
      style={[
        styles.textArea,
        fieldToneStyle(colors, { tone, error, focused }),
        { color: colors.fg, minHeight: Math.max(96, (24 * numberOfLines) + 24) },
        style,
      ]}
      placeholderTextColor={colors.fgSubtle}
      {...props}
    />
  );
}

const styles = StyleSheet.create({
  textArea: {
    ...type.body,
    borderRadius: radius.md,
    paddingHorizontal: space['4'],
    paddingVertical: space['3'],
  },
});
