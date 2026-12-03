import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { userApi } from "@/services/api/user";
import { settingsStorage } from "@/services/storage/settingsStorage";
import type { PushPlatform } from "@/types/auth";
import { describeError, logger } from "@/utils/logger";

// Foreground: show the notification, but no sound and no badge changes.
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

// Give the screen that just succeeded a moment to close before the OS prompt appears over it.
const ASK_DELAY_MS = 1500;

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** Push needs a real iOS/Android device; simulators can't get a token. */
function pushPlatform(): PushPlatform | null {
  if (!Device.isDevice) return null;
  return Platform.OS === "ios" || Platform.OS === "android" ? Platform.OS : null;
}

function getProjectId(): string | undefined {
  const fromExtra = Constants.expoConfig?.extra?.eas?.projectId;
  return typeof fromExtra === "string" && fromExtra
    ? fromExtra
    : Constants.easConfig?.projectId;
}

async function ensureAndroidChannel(): Promise<void> {
  if (Platform.OS !== "android") return;
  // Android 13+ only shows the permission prompt once a channel exists.
  await Notifications.setNotificationChannelAsync("default", {
    name: "Tips and reminders",
    importance: Notifications.AndroidImportance.DEFAULT,
  });
}

/**
 * OS-level notification permission: "granted", "denied" (refused, and the OS won't prompt again,
 * so only the phone's settings can change it) or "undetermined" (never asked, or can still ask).
 */
export async function getPushPermissionStatus(): Promise<
  "granted" | "denied" | "undetermined"
> {
  try {
    const { status, canAskAgain } = await Notifications.getPermissionsAsync();
    if (status === "granted") return "granted";
    return status === "denied" && !canAskAgain ? "denied" : "undetermined";
  } catch (error) {
    logger.warn("Could not read notification permission:", describeError(error));
    return "undetermined";
  }
}

/** Get this device's Expo push token and register it with the backend. Never throws. */
async function registerToken(): Promise<void> {
  const platform = pushPlatform();
  if (!platform) return;
  try {
    const projectId = getProjectId();
    if (!projectId) {
      logger.warn("Push registration skipped: no EAS project id in the app config");
      return;
    }
    await ensureAndroidChannel();
    const { data: token } = await Notifications.getExpoPushTokenAsync({ projectId });
    await userApi.registerPushToken(token, platform);
    await settingsStorage.setRegisteredPushToken(token);
  } catch (error) {
    // Offline, no FCM/APNs credentials yet, ...: syncPushRegistration retries on the next app start.
    logger.warn("Push registration failed:", describeError(error));
  }
}

let asking: Promise<void> | null = null;

/**
 * Ask for notification permission, once ever, and register the device when it is granted.
 * Call it after a successful create (client, product, invoice, expense, AI extraction), never
 * at launch. Fire and forget; it never throws.
 */
export function maybeAskForPushPermission(): Promise<void> {
  if (!asking) {
    asking = ask().finally(() => {
      asking = null;
    });
  }
  return asking;
}

async function ask(): Promise<void> {
  try {
    if (!pushPlatform()) return;
    if (await settingsStorage.hasAskedPushPermission()) return;

    await delay(ASK_DELAY_MS);
    const current = await Notifications.getPermissionsAsync();
    if (current.status === "granted") {
      await settingsStorage.markPushPermissionAsked();
      await registerToken();
      return;
    }
    if (current.status === "denied" && !current.canAskAgain) {
      await settingsStorage.markPushPermissionAsked();
      return;
    }

    await ensureAndroidChannel();
    // Mark first: if the app is killed while the prompt is up, we still don't ask twice.
    await settingsStorage.markPushPermissionAsked();
    const result = await Notifications.requestPermissionsAsync();
    if (result.status === "granted") await registerToken();
  } catch (error) {
    logger.warn("Push permission request failed:", describeError(error));
  }
}

/**
 * On app start (signed in): if permission is granted, register the current token. Always posts:
 * the backend upsert is idempotent and moves the token to the signed-in account, which covers a
 * first attempt that was offline, a rotated token, and a different account signing in.
 */
export async function syncPushRegistration(): Promise<void> {
  if (!pushPlatform()) return;
  await retryPendingPushTokenDelete();
  if ((await getPushPermissionStatus()) !== "granted") return;
  await registerToken();
}

/**
 * Logout: tell the backend to forget this device. Call before the auth tokens are cleared.
 * The local record is cleared only once the DELETE succeeded. If it fails (offline), the token is
 * parked as "pending delete" (sign-out clears the normal record) and retried by
 * syncPushRegistration on the next app start / sign-in, so the signed-out phone doesn't keep
 * getting the old account's pushes longer than it has to.
 */
export async function unregisterPushToken(): Promise<void> {
  let token: string | null = null;
  try {
    token = await settingsStorage.getRegisteredPushToken();
    if (!token) return;
    await userApi.deletePushToken(token);
    await settingsStorage.clearRegisteredPushToken();
  } catch (error) {
    logger.warn("Could not remove push token on logout:", describeError(error));
    if (token) await settingsStorage.setPendingPushTokenDelete(token);
  }
}

/** Retry a push token delete that failed at logout. Runs before registering; never throws. */
async function retryPendingPushTokenDelete(): Promise<void> {
  try {
    const pending = await settingsStorage.getPendingPushTokenDelete();
    if (!pending) return;
    await userApi.deletePushToken(pending);
    await settingsStorage.clearPendingPushTokenDelete();
  } catch (error) {
    logger.warn("Could not retry the push token delete:", describeError(error));
  }
}

const NOTIFICATION_ROUTES = {
  "invoyq://invoices/create": "/(tabs)/invoices/create",
} as const;

/** Screen for a notification's `data.url`, or null for a URL we don't know. */
export function routeForNotificationUrl(
  url: unknown,
): (typeof NOTIFICATION_ROUTES)[keyof typeof NOTIFICATION_ROUTES] | null {
  if (typeof url !== "string") return null;
  return url in NOTIFICATION_ROUTES
    ? NOTIFICATION_ROUTES[url as keyof typeof NOTIFICATION_ROUTES]
    : null;
}
