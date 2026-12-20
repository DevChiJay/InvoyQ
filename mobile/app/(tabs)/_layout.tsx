import { Tabs, useSegments } from "expo-router";
import { Icon, type IconName } from "@/components/ui/Icon";
import { useTheme } from "@/hooks/useTheme";
import { HamburgerMenu } from "@/components/ui/HamburgerMenu";
import { Platform, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { TAB_BAR_HEIGHT, TAB_BAR_MARGIN } from "@/constants/colors";
import { fontFamilies, radius, shadows } from "@/constants/theme";

export default function TabLayout() {
  const { colors, isDark } = useTheme();
  const insets = useSafeAreaInsets();
  const segments = useSegments();

  // Form-like and drill-down screens take the whole screen; the floating bar
  // would otherwise cover their footers and primary actions.
  const FULL_SCREEN_ROUTES = [
    "create",
    "edit",
    "[id]",
    "profile",
    "business",
    "change-password",
  ];
  const shouldHideTabBar =
    (segments[1] === "stats") ||
    (segments.length >= 3 && FULL_SCREEN_ROUTES.includes(segments[2] as string));

  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.accentFg,
        tabBarInactiveTintColor: colors.fgMuted,
        tabBarStyle: shouldHideTabBar
          ? { display: "none" }
          : {
              position: "absolute",
              bottom: Math.max(insets.bottom, TAB_BAR_MARGIN),
              // v1.4: floating bar, 16px side insets, radius 20, shadow-2, line border.
              marginHorizontal: 16,
              backgroundColor: colors.surface,
              borderRadius: radius.xl,
              height: TAB_BAR_HEIGHT,
              paddingBottom: 8,
              paddingTop: 8,
              borderWidth: 1,
              borderColor: colors.line,
              borderTopWidth: 1,
              ...(isDark ? shadows.dark.shadow2 : shadows.light.shadow2),
            },
        tabBarHideOnKeyboard: true,
        // Fixed-size labels: the bar's height is fixed, so scaled text would clip.
        tabBarAllowFontScaling: false,
        tabBarLabelStyle: { fontSize: 12, fontFamily: fontFamilies["600"] },
        headerTitleStyle: { fontFamily: fontFamilies["700"] },
        headerShown: false,
        // The dashboard's JS header has a fixed height; scaled titles clip.
        headerTitleAllowFontScaling: false,
        ...(Platform.OS === "android" && {
          headerStatusBarHeight: insets.top,
        }),
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: "Dashboard",
          tabBarIcon: ({ color, focused }) => (
            <TabIcon name="home" color={color} focused={focused} />
          ),
          headerShown: true,
          headerTransparent: true,
          headerStyle: {
            backgroundColor: "transparent",
          },
          headerTintColor: colors.text,
          headerLeft: () => <HamburgerMenu />,
          ...(Platform.OS === "android" && {
            headerStatusBarHeight: insets.top,
          }),
        }}
      />
      <Tabs.Screen
        name="invoices"
        options={{
          title: "Invoices",
          tabBarIcon: ({ color, focused }) => (
            <TabIcon name="document-text" color={color} focused={focused} />
          ),
        }}
      />
      <Tabs.Screen
        name="products"
        options={{
          title: "Products",
          tabBarIcon: ({ color, focused }) => (
            <TabIcon name="pricetag" color={color} focused={focused} />
          ),
        }}
      />
      <Tabs.Screen
        name="settings"
        options={{
          title: "Settings",
          tabBarIcon: ({ color, focused }) => (
            <TabIcon name="settings" color={color} focused={focused} />
          ),
        }}
      />
      <Tabs.Screen
        name="clients"
        options={{
          href: null,
        }}
      />
      <Tabs.Screen
        name="expenses"
        options={{
          href: null,
        }}
      />
      <Tabs.Screen
        name="stats"
        options={{
          href: null,
        }}
      />
    </Tabs>
  );
}

/** Active tab: the icon sits in a 56x32 accent-soft pill (v1.4). */
function TabIcon({ name, color, focused }: { name: IconName; color: string; focused: boolean }) {
  const { colors } = useTheme();
  return (
    <View
      style={{
        width: 56,
        height: 32,
        borderRadius: radius.full,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: focused ? colors.accentSoft : "transparent",
      }}
    >
      <Icon name={name} size={22} color={color} />
    </View>
  );
}
