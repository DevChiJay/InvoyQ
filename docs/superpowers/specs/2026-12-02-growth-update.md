# Growth update spec (2026-12-02)

Source: the product owner's request of 2026-12-02, copied as given, followed by the answers given after the plan review. Where the repo differs (MongoDB, not Supabase), the plan says how each point maps.

InvoyQ growth update: (1) welcome + first-invoice nudges, (2) Pro subscriptions through Paystack on the web, (3) the system in-app review prompt on iOS and Android.

## Decisions (made, don't reopen)

### 1. Welcome and nudge messages
- Channels: email to every verified user; push on mobile only when the user allowed notifications (ask for permission after their first successful action, never on first launch).
- Sequence, per user, from signup:
  - Welcome right after email verification: what InvoyQ does, the one action to take now ("paste a WhatsApp order and get an invoice"), a deep link that opens the create-invoice screen.
  - Nudge 1 at 24 hours, only if they have 0 invoices: a 3-step how-to with one screenshot.
  - Nudge 2 on day 3, only if still 0 invoices: the manual "create invoice" path for people who don't want AI.
  - Stop after day 7 or as soon as the first invoice exists. Never more than one message a day.
- A scheduled job on the backend (cron-style, idempotent, a sent-log table keyed by user + message so nothing ever sends twice). Times in Africa/Lagos.
- Every email has an unsubscribe link that works without login; push respects the device setting. Store the opt-out.
- Plain, friendly copy, no exclamation marks in subject lines, sender "InvoyQ". (Copy approved in the plan.)
- Existing users who signed up in the last 14 days and still have 0 invoices get Nudge 2 once, the day this ships. Nobody older gets anything.
- Add counts to the stats endpoint: welcomes sent, nudges sent, first invoices within 7 days of signup, so Product Pulse can see if activation moves.

### 2. Pro through Paystack (web only)
- Pro is ₦15,000 a month (NGN only for now; the $20 USD price stays on the site but isn't sold until later). Create the Paystack plan from code or document the dashboard step; keep the plan code in env.
- Web: an Upgrade page and button for signed-in users. Initialize the transaction server-side with the plan, redirect to Paystack, verify on return (never trust the query string), and confirm through the webhook.
- Webhook: verify the x-paystack-signature HMAC SHA512 of the raw body before anything else, answer 200 fast, process idempotently by event id. Handle charge.success, subscription.create, subscription.not_renew, subscription.disable and invoice.payment_failed. Store subscription code, email token, status, current period end and the Paystack customer code on the user.
- Pro state lives on the backend and is the only thing that lifts the free caps (100 invoices, 10 AI extractions a month). Grace: keep Pro until the paid period ends after a cancel or failed renewal, then drop to free without deleting anything.
- Manage plan on the web: show status and next charge date, cancel (disable the subscription through the API), and Paystack's update-card link.
- Mobile apps: show "Pro" badge and the raised limits for Pro users. Do not show prices, an upgrade button, or any link, text or instruction pointing to the web checkout, on iOS or Android. When a free user hits a cap in the app, show the limit message only.
- Keys: test keys everywhere except production. Refuse to start a non-production server with a live secret key, and refuse mixed test/live keys. Keys only in env files that are git-ignored; never print or log them. Add the vars to .env.example with placeholders.
- Webhook URL and callback URL documented for the Paystack dashboard (test and live).

### 3. In-app review prompt
- expo-store-review: call the system prompt (requestReview) only when StoreReview.hasAction() is true.
- Trigger: right after the user's 3rd successful invoice is shared or downloaded, and again at most once every 90 days after that. Never on first launch, never after an error, never mid-task.
- No "Do you like InvoyQ?" pre-question that only sends happy users to the store (Google Play forbids gating reviews). Just the system prompt.
- Settings gets a plain "Rate InvoyQ" row that opens the store listing (App Store write-review URL with action=write-review, Play Store listing) for people who want to rate on their own.
- Web: nothing.
- Record when the prompt was requested (not whether a review was left; the OS doesn't tell us).

### Tests
The nudge scheduler (who gets what and when, stop conditions, no double sends, opt-out), the webhook signature check and every event path, Pro limits on the backend, and the review trigger rule. Integration tests run against Paystack test keys only.

### Done
Lint, type checks and tests pass on web, backend and app; a full test-mode Pro purchase, renewal (simulate) and cancel on the web. Don't deploy and don't push. The owner reviews first.

## Answers after plan review
- Delete all existing backend tests; write only the tests this work needs.
- The owner tests the Android review prompt.
- Do what's necessary for the Paystack test.
- No mobile builds or store submissions.
- Subagent-driven execution.
