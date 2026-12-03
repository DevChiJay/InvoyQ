import { useEffect, useRef } from "react";
import { router, useSegments } from "expo-router";
import * as Notifications from "expo-notifications";
import { routeForNotificationUrl } from "@/services/notifications";

/**
 * Opens the screen a tapped notification points at (`data.url`). Works for taps while the app is
 * running and for the tap that launched it. Waits until the signed-in area is showing, so a
 * cold start isn't routed before the root layout's own redirect, and a signed-out user is never
 * sent past the login screen. Unknown URLs are ignored.
 */
export function useNotificationRouting() {
  const response = Notifications.useLastNotificationResponse();
  const segments = useSegments();
  const handled = useRef<string | null>(null);
  const inTabs = segments[0] === "(tabs)";

  useEffect(() => {
    if (!response || !inTabs) return;
    if (response.actionIdentifier !== Notifications.DEFAULT_ACTION_IDENTIFIER) return;
    const id = response.notification.request.identifier;
    if (handled.current === id) return;
    handled.current = id;

    const route = routeForNotificationUrl(
      response.notification.request.content.data?.url,
    );
    if (route) router.push(route);
  }, [response, inTabs]);
}
