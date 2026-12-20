import { fontFamilies } from "./theme";

export const Typography = {
  sizes: {
    xs: 12,
    sm: 14,
    md: 16,
    lg: 18,
    xl: 20,
    "2xl": 24,
    "3xl": 30,
    "4xl": 36,
  },
  weights: {
    regular: "400" as const,
    medium: "500" as const,
    semibold: "600" as const,
    bold: "700" as const,
  },
  lineHeights: {
    tight: 1.2,
    normal: 1.5,
    relaxed: 1.75,
  },
};

// Plus Jakarta Sans (v1.4). Prefer the `type` styles in constants/theme.ts for new code.
export const FontFamilies = {
  regular: fontFamilies["400"],
  medium: fontFamilies["500"],
  semibold: fontFamilies["600"],
  bold: fontFamilies["700"],
};
