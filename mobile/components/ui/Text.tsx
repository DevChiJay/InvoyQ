import type { ComponentRef, Ref } from 'react';
import {
  StyleSheet,
  Text as RNText,
  TextInput as RNTextInput,
  type StyleProp,
  type TextInputProps,
  type TextProps,
  type TextStyle,
} from 'react-native';
import { fontFamilies } from '@/constants/theme';

type Weight = 400 | 500 | 600 | 700 | 800;

const WEIGHTS: readonly Weight[] = [400, 500, 600, 700, 800];

const toWeight = (w: TextStyle['fontWeight']): Weight => {
  if (w === undefined || w === 'normal') return 400;
  if (w === 'bold') return 700;
  const n = typeof w === 'number' ? w : Number(w);
  if (Number.isNaN(n)) return 400;
  // Nearest loaded weight (100–300 → 400, 900 → 800).
  return WEIGHTS.reduce((best, cur) => (Math.abs(cur - n) < Math.abs(best - n) ? cur : best), 400);
};

/**
 * Plus Jakarta Sans ships one font file per weight, and Android ignores `fontWeight` with custom
 * fonts, so the family is chosen from the style's `fontWeight`. A style that names its own
 * `fontFamily` (other than the old "System") is left alone.
 */
export function withAppFont(style: StyleProp<TextStyle>): StyleProp<TextStyle> {
  const flat = StyleSheet.flatten(style) ?? {};
  if (flat.fontFamily && flat.fontFamily !== 'System') return style;
  const { fontWeight, ...rest } = flat;
  return { ...rest, fontFamily: fontFamilies[String(toWeight(fontWeight)) as keyof typeof fontFamilies] };
}

export type AppTextProps = TextProps & { ref?: Ref<ComponentRef<typeof RNText>> };

/** Drop-in for react-native's Text that renders in the app font. */
export function Text({ style, ...props }: AppTextProps) {
  return <RNText {...props} style={withAppFont(style)} />;
}

export type AppTextInputProps = TextInputProps & { ref?: Ref<ComponentRef<typeof RNTextInput>> };

/** Drop-in for react-native's TextInput that renders in the app font. */
export function TextInput({ style, ...props }: AppTextInputProps) {
  return <RNTextInput {...props} style={withAppFont(style)} />;
}

// Instance types under the same names, so `useRef<TextInput>(null)` keeps working after switching imports.
// A value and a type may share a name in TypeScript; this mirrors how react-native exports them.
// eslint-disable-next-line @typescript-eslint/no-redeclare
export type Text = ComponentRef<typeof RNText>;
// eslint-disable-next-line @typescript-eslint/no-redeclare
export type TextInput = ComponentRef<typeof RNTextInput>;
