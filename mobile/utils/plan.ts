/** The backend stores naive UTC timestamps (no zone suffix); read them as UTC. */
export function parseUtc(raw: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : `${raw}Z`);
}

type Subscription = {
  is_pro: boolean;
  subscription_end_date?: string | null;
};

/**
 * Pro means `is_pro` and a subscription that hasn't run out. No end date means it never lapses;
 * an unreadable end date counts as lapsed. Mirrors the web's `isProActive`.
 */
export function isProActive(
  subscription: Subscription | null | undefined,
  now: Date = new Date(),
): boolean {
  if (!subscription?.is_pro) return false;
  if (!subscription.subscription_end_date) return true;
  return parseUtc(subscription.subscription_end_date).getTime() > now.getTime();
}
