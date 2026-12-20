/**
 * Single-flight token refresh for the axios 401 handler (services/api/client.ts).
 *
 * Every request that gets a 401 awaits the same in-flight refresh promise. There is no queue of
 * callbacks to flush, so a 401 that arrives late (while the failed refresh is still clearing
 * tokens) can't be left waiting forever: it either awaits the promise that is about to settle or,
 * once that promise is cleared, starts a new refresh of its own. A queued request that was never
 * flushed used to keep its React Query query "fetching" for the life of the app, which showed as
 * the dashboard spinning after sign-in.
 *
 * Kept free of React Native imports so it can be exercised with plain Node.
 */
export type RefreshGate = {
  /** Resolves with the new access token, or rejects once for every waiter if the refresh fails. */
  refresh: () => Promise<string>;
};

export function createRefreshGate(doRefresh: () => Promise<string>): RefreshGate {
  let inFlight: Promise<string> | null = null;

  return {
    refresh() {
      if (!inFlight) {
        inFlight = doRefresh().finally(() => {
          inFlight = null;
        });
      }
      return inFlight;
    },
  };
}
