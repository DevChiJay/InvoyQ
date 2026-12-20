// Text-safe variants (`*Text`) exist because the brand/status fills are too light
// to use as text on white or tinted surfaces (WCAG AA 4.5:1). Use `colors.successText`
// etc. for text and icons; use `colors.success` for fills and borders.
import { radius, shadows, space, size, themeColors } from './theme';

// v1.4 refresh: every colour comes from the design tokens (constants/theme.ts, generated from
// design/refresh/tokens/tokens.json). The token names (canvas, surface, fg, fgMuted, accent,
// accentSoft, aiSoft, successSoft, ...) are available directly; the older names below are kept
// and pointed at the matching token so existing screens pick up the refresh unchanged.
// Text-safe variants (`*Text`) are for text and icons; plain status names are for fills and dots.
const legacy = (t: typeof themeColors.light | typeof themeColors.dark, mode: 'light' | 'dark') => ({
  primary: t.accent,            // Primary fills and buttons
  primaryLight: themeColors.dark.accent,
  primaryDark: t.accentPressed,
  primarySoft: t.accentSoft,    // Tinted container behind primary icons
  primaryText: t.accentFg,      // Links and primary-coloured text on surfaces
  onPrimary: t.onAccent,        // Text/icons on primary fills
  // No token equivalent: kept at their pre-refresh values for screens outside the refresh.
  secondary: mode === 'light' ? '#0F172A' : '#334155',
  secondaryLight: mode === 'light' ? '#E2E8F0' : '#475569',
  teal: '#14B8A6',
  tealLight: '#5EEAD4',
  gold: '#FACC15',
  background: t.canvas,
  surfaceElevated: t.surface,   // Tab bar, headers, sheets
  surfaceVariant: t.surfaceSunken,
  inputBackground: t.surface,
  text: t.fg,
  textSecondary: t.fgMuted,
  textTertiary: t.fgSubtle,
  border: t.line,
  borderLight: t.surfaceSunken,
  error: t.danger,
  errorLight: t.dangerSoft,
  errorText: t.dangerFg,
  successLight: t.successSoft,
  successText: t.successFg,
  warningLight: t.warningSoft,
  warningText: t.warningFg,
  infoLight: t.infoSoft,
  infoText: t.infoFg,
});

export const Colors = {
  light: { ...themeColors.light, ...legacy(themeColors.light, 'light') },
  dark: { ...themeColors.dark, ...legacy(themeColors.dark, 'dark') },
};

export type AppColors = typeof Colors.light;

export const Spacing = {
  xs: space['1'],
  sm: space['2'],
  md: space['4'],
  lg: space['6'],
  xl: space['8'],
  xxl: space['12'],
};

export const BorderRadius = {
  sm: radius.sm,
  md: radius.md,
  lg: radius.lg,
  xl: radius.xl,
  xxl: radius.xl,
  full: radius.full,
};

// Light-theme shadows (dark surfaces lean on borders; see Shadows usage with `isDark`).
export const Shadows = {
  none: {
    shadowColor: 'transparent',
    shadowOffset: { width: 0, height: 0 },
    shadowOpacity: 0,
    shadowRadius: 0,
    elevation: 0,
  },
  sm: shadows.light.shadow1,
  md: shadows.light.shadow2,
  lg: shadows.light.shadow3,
  xl: shadows.light.shadow3,
};

// Minimum interactive size (Apple HIG 44pt, Material 48dp).
export const MIN_TOUCH_TARGET = size.tapMin;

// Slop that lifts a smaller visual control to the minimum touch target.
export const HIT_SLOP = { top: 8, bottom: 8, left: 8, right: 8 } as const;

// The floating tab bar (see app/(tabs)/_layout.tsx) is absolutely positioned,
// so scrolling content must reserve this much space beneath it.
export const TAB_BAR_HEIGHT = size.tabbarH;
export const TAB_BAR_MARGIN = 20;
