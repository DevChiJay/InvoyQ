import { useCallback, useEffect, useState } from "react";
import { AppState } from "react-native";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { userApi } from "@/services/api/user";
import { getPushPermissionStatus } from "@/services/notifications";
import type { UserRead, UserUpdate } from "@/types/auth";
import { AUTH_KEYS, useAuth } from "./useAuth";

type GrowthPrefs = Pick<UserUpdate, "growth_email_opt_out" | "push_opt_out">;

/**
 * Tips by email / tips as notifications. The switches show the inverse of the backend's
 * `growth_email_opt_out` / `push_opt_out`, update at once and roll back if the request fails.
 */
export function useNotificationSettings() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [osPermission, setOsPermission] = useState<
    "granted" | "denied" | "undetermined"
  >("undetermined");

  const refreshPermission = useCallback(() => {
    void getPushPermissionStatus().then(setOsPermission);
  }, []);

  // The user can change this in the phone's settings and come back
  useEffect(() => {
    refreshPermission();
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") refreshPermission();
    });
    return () => sub.remove();
  }, [refreshPermission]);

  const mutation = useMutation({
    mutationFn: (prefs: GrowthPrefs) => userApi.updateMe(prefs),
    onMutate: async (prefs) => {
      await queryClient.cancelQueries({ queryKey: AUTH_KEYS.currentUser });
      const previous = queryClient.getQueryData<UserRead | null>(
        AUTH_KEYS.currentUser,
      );
      queryClient.setQueryData<UserRead | null>(
        AUTH_KEYS.currentUser,
        (old) => (old ? { ...old, ...prefs } : old),
      );
      return { previous };
    },
    onError: (_error, _prefs, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(AUTH_KEYS.currentUser, context.previous);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: AUTH_KEYS.currentUser });
    },
  });

  return {
    ready: !!user,
    emailTips: !(user?.growth_email_opt_out ?? false),
    pushTips: !(user?.push_opt_out ?? false),
    pushBlockedByOs: osPermission === "denied",
    error: mutation.isError,
    setEmailTips: (on: boolean) =>
      mutation.mutate({ growth_email_opt_out: !on }),
    setPushTips: (on: boolean) => mutation.mutate({ push_opt_out: !on }),
  };
}
