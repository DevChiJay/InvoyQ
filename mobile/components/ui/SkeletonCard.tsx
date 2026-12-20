import React from 'react';
import { View, StyleSheet, Animated, AccessibilityInfo, StyleProp, ViewStyle } from 'react-native';
import { useTheme } from '@/hooks/useTheme';
import { Spacing } from '@/constants/colors';
import { radius } from '@/constants/theme';
import { useEffect, useRef } from 'react';

interface SkeletonCardProps {
  height?: number;
  marginBottom?: number;
  style?: StyleProp<ViewStyle>;
}

export function SkeletonCard({ height = 120, marginBottom = Spacing.md, style }: SkeletonCardProps) {
  const { colors } = useTheme();
  const shimmerAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    let shimmer: Animated.CompositeAnimation | undefined;
    let cancelled = false;
    // Respect the system "Reduce Motion" setting: show a static placeholder.
    AccessibilityInfo.isReduceMotionEnabled().then((reduce) => {
      if (cancelled || reduce) return;
      shimmer = Animated.loop(
      Animated.sequence([
        Animated.timing(shimmerAnim, {
          toValue: 1,
          duration: 1000,
          useNativeDriver: true,
        }),
        Animated.timing(shimmerAnim, {
          toValue: 0,
          duration: 1000,
          useNativeDriver: true,
        }),
      ])
    );
      shimmer.start();
    });

    return () => {
      cancelled = true;
      shimmer?.stop();
    };
  }, []);

  const opacity = shimmerAnim.interpolate({
    inputRange: [0, 1],
    outputRange: [0.55, 1],
  });

  return (
    <Animated.View
      style={[
        styles.skeleton,
        {
          height,
          marginBottom,
          // v1.4: a surface card with sunken placeholder bars.
          backgroundColor: colors.surface,
          borderColor: colors.line,
          opacity,
        },
        style,
      ]}
    >
      <View style={styles.content}>
        <View style={[styles.line, styles.lineShort, { backgroundColor: colors.surfaceSunken }]} />
        <View style={[styles.line, styles.lineMedium, { backgroundColor: colors.surfaceSunken }]} />
        <View style={[styles.line, styles.lineLong, { backgroundColor: colors.surfaceSunken }]} />
      </View>
    </Animated.View>
  );
}

interface SkeletonListProps {
  count?: number;
}

export function SkeletonList({ count = 5 }: SkeletonListProps) {
  return (
    <View style={styles.container}>
      {Array.from({ length: count }).map((_, index) => (
        <SkeletonCard key={index} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    padding: Spacing.md,
  },
  skeleton: {
    borderRadius: radius.lg,
    borderWidth: 1,
    padding: Spacing.md,
    overflow: 'hidden',
  },
  content: {
    gap: Spacing.sm,
  },
  line: {
    height: 14,
    borderRadius: radius.sm,
  },
  lineShort: {
    width: '40%',
  },
  lineMedium: {
    width: '60%',
  },
  lineLong: {
    width: '80%',
  },
});
