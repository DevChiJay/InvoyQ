import { useMutation, useQueryClient } from "@tanstack/react-query";
import { userApi } from "@/services/api/user";
import type { UserRead, UserUpdate } from "@/types/auth";
import { AUTH_KEYS, useAuth } from "./useAuth";

type GrowthPrefs = Pick<UserUpdate, "growth_email_opt_out">;

/**
 * "Tips by email" switch. Shows the inverse of the backend's `growth_email_opt_out`, updates at
 * once and rolls back if the request fails.
 */
export function useNotificationSettings() {
  const { user } = useAuth();
  const queryClient = useQueryClient();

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
    error: mutation.isError,
    setEmailTips: (on: boolean) =>
      mutation.mutate({ growth_email_opt_out: !on }),
  };
}
