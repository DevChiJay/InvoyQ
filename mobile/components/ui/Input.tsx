import React, { useState } from 'react';
import { StyleSheet, TextInputProps } from 'react-native';
import { TextInput } from '@/components/ui/Text';
import { useTheme } from '@/hooks/useTheme';
import { radius, size, space, type } from '@/constants/theme';
import { fieldToneStyle, type FieldTone } from './fieldTone';

interface InputProps extends TextInputProps {
  error?: boolean;
  /** AI-filled or "check this" styling (see fieldTone.ts). */
  tone?: FieldTone;
}

export function Input({ error, tone, style, onFocus, onBlur, ...props }: InputProps) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <TextInput
      accessibilityLabel={props.accessibilityLabel ?? props.placeholder}
      onFocus={(e) => {
        setFocused(true);
        onFocus?.(e);
      }}
      onBlur={(e) => {
        setFocused(false);
        onBlur?.(e);
      }}
      style={[
        styles.input,
        fieldToneStyle(colors, { tone, error, focused }),
        { color: colors.fg },
        style,
      ]}
      placeholderTextColor={colors.fgSubtle}
      {...props}
    />
  );
}

const styles = StyleSheet.create({
  input: {
    ...type.body,
    minHeight: size.controlMd,
    borderRadius: radius.md,
    paddingHorizontal: space['4'],
  },
});
