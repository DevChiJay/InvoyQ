import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ScrollView,
  Alert,
  Image,
  Linking,
  Switch,
} from "react-native";
import { Stack, router } from "expo-router";
import { useTabBarInset } from "@/hooks/useTabBarInset";
import * as Updates from "expo-updates";
import { useEffect, useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { useTheme } from "@/hooks/useTheme";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Spacing, BorderRadius } from "@/constants/colors";
import { Typography } from "@/constants/typography";
import { Ionicons } from "@expo/vector-icons";
import { ProBadge } from "@/components/ui/ProBadge";
import { isProActive } from "@/utils/plan";
import { useNotificationSettings } from "@/hooks/useNotificationSettings";
import { getStoreReviewUrl, openStoreReviewPage } from "@/services/review";

export default function SettingsScreen() {
  const { user, logout } = useAuth();
  const { colors } = useTheme();
  const notifications = useNotificationSettings();
  const { contentBottom } = useTabBarInset();
  const [isChecking, setIsChecking] = useState(false);
  const [updateMessage, setUpdateMessage] = useState<string | null>(null);

  const { currentlyRunning, isUpdateAvailable, isUpdatePending } =
    Updates.useUpdates();

  useEffect(() => {
    if (isUpdatePending) {
      // Update has successfully downloaded; apply it now
      Alert.alert(
        "Update Ready",
        "A new update has been downloaded. The app will restart to apply the update.",
        [{ text: "OK", onPress: () => Updates.reloadAsync() }],
      );
    }
  }, [isUpdatePending]);

  const handleLogout = async () => {
    Alert.alert("Logout", "Are you sure you want to logout?", [
      { text: "Cancel", style: "cancel" },
      { text: "Logout", style: "destructive", onPress: () => logout() },
    ]);
  };

  const handleCheckForUpdates = async () => {
    // Updates are only available in production builds, not in Expo Go or development
    if (!Updates.isEnabled) {
      Alert.alert(
        "Updates Not Available",
        "App updates are only available in production builds. This feature is disabled in development mode.",
        [{ text: "OK" }],
      );
      return;
    }

    try {
      setIsChecking(true);
      setUpdateMessage(null);

      const update = await Updates.checkForUpdateAsync();

      if (update.isAvailable) {
        setUpdateMessage("Downloading update...");
        await Updates.fetchUpdateAsync();
        setUpdateMessage("Update downloaded! Restarting...");
      } else {
        setUpdateMessage("You are already on the latest version!");
        setTimeout(() => setUpdateMessage(null), 3000);
      }
    } catch (error) {
      const errorMessage =
        error instanceof Error ? error.message : "Unknown error";
      console.error("Update check error:", error);
      Alert.alert(
        "Update Error",
        `Failed to check for updates: ${errorMessage}`,
        [{ text: "OK" }],
      );
      setUpdateMessage(null);
    } finally {
      setIsChecking(false);
    }
  };

  const handleProfilePress = () => {
    router.push("/settings/profile");
  };

  return (
    <ScrollView
      style={[styles.container, { backgroundColor: colors.background }]}
      contentContainerStyle={[
        styles.content,
        { paddingBottom: contentBottom },
      ]}
    >
      <Stack.Screen
        options={{
          title: "Settings",
          headerStyle: { backgroundColor: colors.surface },
          headerTintColor: colors.text,
        }}
      />
      {/* User Profile Card */}
      <TouchableOpacity onPress={handleProfilePress}>
        <Card variant="elevated" style={styles.profileCard}>
          <View style={styles.profileHeader}>
            {user?.avatar_url ? (
              <Image
                source={{ uri: user.avatar_url }}
                style={styles.avatarImage}
              />
            ) : (
              <View
                style={[styles.avatar, { backgroundColor: colors.primary }]}
              >
                <Text style={styles.avatarText}>
                  {user?.full_name?.charAt(0).toUpperCase() ||
                    user?.email.charAt(0).toUpperCase()}
                </Text>
              </View>
            )}
            <View style={styles.profileInfo}>
              <View style={styles.nameRow}>
                <Text
                  style={[styles.userName, { color: colors.text }]}
                  numberOfLines={1}
                >
                  {user?.full_name || "User"}
                </Text>
                {isProActive(user) && <ProBadge />}
              </View>
              <Text style={[styles.userEmail, { color: colors.textSecondary }]}>
                {user?.email}
              </Text>
            </View>
            <Ionicons
              name="chevron-forward"
              size={20}
              color={colors.textTertiary}
            />
          </View>
        </Card>
      </TouchableOpacity>

      {/* Settings Sections */}
      <Text style={[styles.sectionTitle, { color: colors.textSecondary }]}>
        ACCOUNT
      </Text>

      <Card variant="elevated" style={styles.section}>
        <SettingItem
          icon="person-outline"
          title="Profile"
          subtitle="Update your personal information"
          onPress={() => router.push("/settings/profile")}
          colors={colors}
        />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <SettingItem
          icon="business-outline"
          title="Business Info"
          subtitle="Company details and branding"
          onPress={() => router.push("/settings/business")}
          colors={colors}
        />
      </Card>

      <Text style={[styles.sectionTitle, { color: colors.textSecondary }]}>
        NOTIFICATIONS
      </Text>

      <Card variant="elevated" style={styles.section}>
        <ToggleItem
          icon="mail-outline"
          title="Tips by email"
          subtitle="Short emails that help you get started"
          value={notifications.emailTips}
          onValueChange={notifications.setEmailTips}
          disabled={!notifications.ready}
          colors={colors}
        />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <ToggleItem
          icon="notifications-outline"
          title="Tips as notifications"
          subtitle={
            notifications.pushBlockedByOs
              ? "Notifications are off for InvoyQ. Turn them on in your phone's settings."
              : "Occasional reminders on this phone"
          }
          value={notifications.pushTips && !notifications.pushBlockedByOs}
          onValueChange={notifications.setPushTips}
          disabled={!notifications.ready || notifications.pushBlockedByOs}
          colors={colors}
        />
      </Card>
      {notifications.error && (
        <Text style={[styles.toggleError, { color: colors.errorText }]}>
          Could not save that change. Check your connection and try again.
        </Text>
      )}

      <Text style={[styles.sectionTitle, { color: colors.textSecondary }]}>
        APP
      </Text>

      <Card variant="elevated" style={styles.section}>
        <SettingItem
          icon="moon-outline"
          title="Appearance"
          subtitle="Matches your device's light or dark setting"
          colors={colors}
        />
      </Card>

      <Text style={[styles.sectionTitle, { color: colors.textSecondary }]}>
        SUPPORT
      </Text>

      <Card variant="elevated" style={styles.section}>
        <SettingItem
          icon="help-circle-outline"
          title="Help"
          subtitle="Learn how to use InvoyQ"
          onPress={() =>
            Linking.openURL(
              `${process.env.EXPO_PUBLIC_FRONTEND_URL}/how-to-use`,
            )
          }
          colors={colors}
        />
        <View style={[styles.divider, { backgroundColor: colors.border }]} />
        <SettingItem
          icon="document-text-outline"
          title="Privacy Policy"
          subtitle="Read our privacy policy"
          onPress={() =>
            Linking.openURL(`${process.env.EXPO_PUBLIC_FRONTEND_URL}/privacy`)
          }
          colors={colors}
        />
        {getStoreReviewUrl() && (
          <>
            <View
              style={[styles.divider, { backgroundColor: colors.border }]}
            />
            <SettingItem
              icon="star-outline"
              title="Rate InvoyQ"
              subtitle="Leave a review in the store"
              onPress={openStoreReviewPage}
              colors={colors}
            />
          </>
        )}
      </Card>

      {/* Logout Button */}
      <Button
        title="Logout"
        onPress={handleLogout}
        variant="outline"
        style={styles.logoutButton}
      />

      {/* Update Check Section */}
      <Card variant="elevated" style={styles.updateCard}>
        <View style={styles.updateContent}>
          <View style={styles.updateHeader}>
            <Ionicons name="sync-outline" size={24} color={colors.primaryText} />
            <View style={styles.updateInfo}>
              <Text style={[styles.updateTitle, { color: colors.text }]}>
                App Updates
              </Text>
              <Text
                style={[styles.updateSubtitle, { color: colors.textSecondary }]}
              >
                {currentlyRunning.isEmbeddedLaunch
                  ? "Running built-in version"
                  : "Running updated version"}
              </Text>
            </View>
          </View>

          {updateMessage && (
            <View
              style={[
                styles.updateMessageContainer,
                { backgroundColor: colors.primarySoft },
              ]}
            >
              <Text style={[styles.updateMessage, { color: colors.primaryText }]}>
                {updateMessage}
              </Text>
            </View>
          )}

          <Button
            title={isChecking ? "Checking..." : "Check for Updates"}
            onPress={handleCheckForUpdates}
            variant="primary"
            style={styles.updateButton}
            disabled={isChecking}
          />
        </View>
      </Card>

      <Text style={[styles.version, { color: colors.textTertiary }]}>
        Version 1.1.1
      </Text>
    </ScrollView>
  );
}

interface SettingItemProps {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  subtitle: string;
  /** Omit for an informational row: no chevron and not tappable. */
  onPress?: () => void;
  colors: ReturnType<typeof useTheme>["colors"];
}

function SettingItem({
  icon,
  title,
  subtitle,
  onPress,
  colors,
}: SettingItemProps) {
  const Row = onPress ? TouchableOpacity : View;

  return (
    <Row
      style={styles.settingItem}
      {...(onPress
        ? {
            onPress,
            accessibilityRole: "button" as const,
            accessibilityLabel: `${title}. ${subtitle}`,
          }
        : { accessible: true, accessibilityLabel: `${title}. ${subtitle}` })}
    >
      <View
        style={[styles.iconContainer, { backgroundColor: colors.primarySoft }]}
      >
        <Ionicons name={icon} size={20} color={colors.primaryText} />
      </View>
      <View style={styles.settingInfo}>
        <Text style={[styles.settingTitle, { color: colors.text }]}>
          {title}
        </Text>
        <Text style={[styles.settingSubtitle, { color: colors.textSecondary }]}>
          {subtitle}
        </Text>
      </View>
      {onPress && (
        <Ionicons name="chevron-forward" size={20} color={colors.textTertiary} />
      )}
    </Row>
  );
}

interface ToggleItemProps {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  subtitle: string;
  value: boolean;
  onValueChange: (value: boolean) => void;
  disabled?: boolean;
  colors: ReturnType<typeof useTheme>["colors"];
}

function ToggleItem({
  icon,
  title,
  subtitle,
  value,
  onValueChange,
  disabled,
  colors,
}: ToggleItemProps) {
  return (
    <View style={styles.settingItem}>
      <View
        style={[styles.iconContainer, { backgroundColor: colors.primarySoft }]}
      >
        <Ionicons name={icon} size={20} color={colors.primaryText} />
      </View>
      <View style={styles.settingInfo}>
        <Text style={[styles.settingTitle, { color: colors.text }]}>
          {title}
        </Text>
        <Text style={[styles.settingSubtitle, { color: colors.textSecondary }]}>
          {subtitle}
        </Text>
      </View>
      <Switch
        value={value}
        onValueChange={onValueChange}
        disabled={disabled}
        trackColor={{ true: colors.primary }}
        accessibilityLabel={title}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  content: {
    padding: Spacing.md,
  },
  profileCard: {
    marginBottom: Spacing.lg,
  },
  profileHeader: {
    flexDirection: "row",
    alignItems: "center",
  },
  avatarImage: {
    width: 64,
    height: 64,
    borderRadius: BorderRadius.full,
    marginRight: Spacing.md,
  },
  avatar: {
    width: 64,
    height: 64,
    borderRadius: BorderRadius.full,
    justifyContent: "center",
    alignItems: "center",
    marginRight: Spacing.md,
  },
  avatarText: {
    fontSize: Typography.sizes["2xl"],
    fontWeight: Typography.weights.bold,
    color: "#FFFFFF",
  },
  profileInfo: {
    flex: 1,
  },
  nameRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    marginBottom: 4,
  },
  userName: {
    flexShrink: 1,
    fontSize: Typography.sizes.xl,
    fontWeight: Typography.weights.semibold,
  },
  toggleError: {
    fontSize: Typography.sizes.sm,
    marginBottom: Spacing.sm,
  },
  userEmail: {
    fontSize: Typography.sizes.sm,
  },
  sectionTitle: {
    fontSize: Typography.sizes.xs,
    fontWeight: Typography.weights.semibold,
    letterSpacing: 0.5,
    marginBottom: Spacing.sm,
    marginTop: Spacing.md,
  },
  section: {
    marginBottom: Spacing.md,
    padding: 0,
  },
  settingItem: {
    flexDirection: "row",
    alignItems: "center",
    padding: Spacing.md,
  },
  iconContainer: {
    width: 40,
    height: 40,
    borderRadius: BorderRadius.md,
    justifyContent: "center",
    alignItems: "center",
    marginRight: Spacing.sm,
  },
  settingInfo: {
    flex: 1,
  },
  settingTitle: {
    fontSize: Typography.sizes.md,
    fontWeight: Typography.weights.medium,
    marginBottom: 2,
  },
  settingSubtitle: {
    fontSize: Typography.sizes.sm,
  },
  divider: {
    height: 1,
    marginHorizontal: Spacing.md,
  },
  logoutButton: {
    marginTop: Spacing.lg,
    marginBottom: Spacing.md,
  },
  updateCard: {
    marginBottom: Spacing.md,
  },
  updateContent: {
    padding: Spacing.md,
  },
  updateHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: Spacing.md,
  },
  updateInfo: {
    marginLeft: Spacing.sm,
    flex: 1,
  },
  updateTitle: {
    fontSize: Typography.sizes.md,
    fontWeight: Typography.weights.semibold,
    marginBottom: 2,
  },
  updateSubtitle: {
    fontSize: Typography.sizes.sm,
  },
  updateMessageContainer: {
    padding: Spacing.sm,
    borderRadius: BorderRadius.sm,
    marginBottom: Spacing.md,
  },
  updateMessage: {
    fontSize: Typography.sizes.sm,
    textAlign: "center",
  },
  updateButton: {
    width: "100%",
  },
  version: {
    fontSize: Typography.sizes.sm,
    textAlign: "center",
    marginBottom: Spacing.xl,
  },
});
