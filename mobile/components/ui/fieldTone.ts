type ToneColors = Record<
  'surface' | 'danger' | 'focusRing' | 'aiSoft' | 'aiLine' | 'warningSoft' | 'warning' | 'lineStrong',
  string
>;
type ToneStyle = { backgroundColor: string; borderColor: string; borderWidth: number };

/**
 * How a form control is drawn. `ai`: the AI filled it (ai-soft fill, ai-line border).
 * `check`: the AI wasn't sure, the person should look (warning-soft fill, 1.5px warning border).
 */
export type FieldTone = 'default' | 'ai' | 'check';

export function fieldToneStyle(
  colors: ToneColors,
  { tone = 'default', error, focused }: { tone?: FieldTone; error?: boolean; focused?: boolean },
): ToneStyle {
  if (error) return { backgroundColor: colors.surface, borderColor: colors.danger, borderWidth: 1.5 };
  if (focused) return { backgroundColor: colors.surface, borderColor: colors.focusRing, borderWidth: 2 };
  if (tone === 'ai') return { backgroundColor: colors.aiSoft, borderColor: colors.aiLine, borderWidth: 1 };
  if (tone === 'check') return { backgroundColor: colors.warningSoft, borderColor: colors.warning, borderWidth: 1.5 };
  return { backgroundColor: colors.surface, borderColor: colors.lineStrong, borderWidth: 1 };
}
