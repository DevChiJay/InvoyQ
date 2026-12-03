import { useEffect } from "react";
import { syncPushRegistration } from "@/services/notifications";

/**
 * Mount inside the signed-in area (the tabs layout). Registers this device's push token when
 * permission was already granted but the backend doesn't have it yet. Never asks for permission.
 */
export function usePushRegistration() {
  useEffect(() => {
    void syncPushRegistration();
  }, []);
}
