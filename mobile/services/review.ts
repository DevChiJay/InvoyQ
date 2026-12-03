import NetInfo from "@react-native-community/netinfo";
import * as StoreReview from "expo-store-review";
import { AppState, Linking, Platform } from "react-native";
import { userApi } from "@/services/api/user";
import { describeError, logger } from "@/utils/logger";

// The share sheet has to be fully gone before the OS review sheet can appear over the invoice.
const SHEET_DISMISS_DELAY_MS = 1000;

const PLAY_STORE_REVIEW_URL =
  "https://play.google.com/store/apps/details?id=com.invoyq.app";

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

let running = false;

/**
 * Call right after an invoice was shared or downloaded successfully (the share/print call
 * resolved without throwing), and nowhere else: never from a button, never in a catch block.
 * The backend decides when to ask (3rd share, then at most every 90 days); the OS decides
 * whether the sheet really shows. Offline or any failure does nothing. Fire and forget.
 */
export async function maybeRequestReview(): Promise<void> {
  if (running) return;
  running = true;
  try {
    const net = await NetInfo.fetch();
    if (net.isConnected === false) return;

    const { request_review } = await userApi.recordInvoiceShared();
    if (!request_review) return;
    if (!(await StoreReview.hasAction())) return;

    await delay(SHEET_DISMISS_DELAY_MS);
    // The user may have left the app during the wait; the OS would drop the sheet silently, so
    // don't ask (and don't record a prompt that never showed).
    if (AppState.currentState !== "active") return;
    await StoreReview.requestReview();
    await userApi.recordReviewPrompt();
  } catch (error) {
    logger.warn("Review prompt skipped:", describeError(error));
  } finally {
    running = false;
  }
}

/** Store listing's "write a review" page for the Settings row, or null if it can't be built. */
export function getStoreReviewUrl(): string | null {
  if (Platform.OS === "android") return PLAY_STORE_REVIEW_URL;
  if (Platform.OS === "ios") {
    const appStoreId = process.env.EXPO_PUBLIC_APP_STORE_ID;
    return appStoreId
      ? `https://apps.apple.com/app/id${appStoreId}?action=write-review`
      : null;
  }
  return null;
}

export async function openStoreReviewPage(): Promise<void> {
  const url = getStoreReviewUrl();
  if (!url) return;
  try {
    await Linking.openURL(url);
  } catch (error) {
    logger.warn("Could not open the store page:", describeError(error));
  }
}
