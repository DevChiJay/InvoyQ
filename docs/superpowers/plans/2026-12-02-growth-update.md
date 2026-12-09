# Growth Update Implementation Plan (nudges, Paystack Pro, in-app review)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship (1) welcome + first-invoice nudges by email and push, (2) Pro at ₦15,000/month through Paystack on the web, (3) the system in-app review prompt on iOS and Android. Work happens on a branch; nothing is pushed, deployed or submitted.

**Architecture:** Everything stateful lives in the FastAPI + MongoDB backend. A standalone, idempotent job (`python -m app.jobs.nudges`) is run by cron every 15 minutes and writes a `message_log` collection with a unique `(user_id, message)` index. Paystack is a Motor-based rewrite of the dead `api/v1/payments.py`; Pro state keeps using the existing `is_pro` + `subscription_end_date` fields, so `is_pro_active()` already gives the grace period. The review-prompt rule lives on the backend (the app has no test runner), and the app only asks it whether to call `StoreReview.requestReview()`.

**Tech Stack:** FastAPI, Motor, pytest + pytest-asyncio (real local MongoDB), httpx; Next.js 15 + TanStack Query; Expo SDK 54, expo-notifications, expo-store-review, Expo Push Service.

**Spec:** the request message of 2026-12-02 (decisions 1–3), copied into `docs/superpowers/specs/2026-12-02-growth-update.md` as the first commit.

## Decisions after plan review (2026-12-02, binding)

- **Delete every existing file in `backend/tests/`** (they stay in git history before 6e712b7). Write a fresh, minimal `conftest.py` and only the tests this plan names. The new tests are tracked in git (remove the `backend/tests/` ignore line) so they're part of the reviewed diff.
- **Android review-prompt check: the user does it.** Not part of this work.
- **Paystack test purchase: do what's necessary**, including a temporary `cloudflared` quick tunnel to the local backend, using the test keys already in `backend/.env`.
- **No mobile builds and no store submissions** of any kind (no `eas build`, no `eas submit`, no iOS dev/TestFlight builds, no release notes). Mobile work is source code only, checked with `npm run type-check` and `npm run lint`.
- Execution: subagent-driven. The message copy below is approved as written.

## What the repo actually has (affects the spec)

| Spec assumption | Repo reality | What the plan does |
|---|---|---|
| Supabase, "sent-log table" | MongoDB (Motor). Supabase only appears in stale `.env.example` comments | `message_log` / `paystack_events` collections with unique indexes in `app/db/indexes_spec.py` |
| Email already sent | SMTP via `services/email.py` (sync `smtplib`), verification + password reset + reminders | Reuse `EmailService._send_email`, add headers + sender name "InvoyQ" for growth mail only |
| Push already sent | **No push at all.** No `expo-notifications`, no token storage | New: token registration, permission prompt, Expo Push Service sender. This and `expo-store-review` are native modules → **new 1.3.0 store build**, and `runtimeVersion` must stop being pinned to `"1.2.0"` (`mobile/TODO-native-release.md` §1) |
| Scheduler | None; backend runs under pm2 on a VPS | Job module + documented cron line (`*/15 * * * *`). Adding it to the VPS is your step at deploy time |
| Paystack wired | `payments.py` imports SQLAlchemy and isn't mounted; `verify_webhook_signature` **returns True when no key is set** | Rewrite on Motor; signature check fails closed |
| Web upgrade UI | Exists (`settings/billing`, `UpgradeModal`, `SubscriptionCard`, "contact us" fallback on `payments_enabled`) | Reuse, point at new endpoints, add manage/cancel |
| App shows limit message only | Backend's 403 message ends with "Upgrade to Pro for unlimited …", and the app shows it verbatim | Message built per `X-Client-Platform`: ios/android get no upgrade sentence |
| Google signups | Created already verified, no verification step | Welcome is due at `verified_at`; for Google users that is signup time |
| Pushing | **A push to `main` auto-deploys backend and frontend** (`.github/workflows/deploy-*.yml`) | All work on branch `feat/growth-update`; no push |
| Tests | `backend/tests/` is **git-ignored** (commit 6e712b7) | See question 1 at the bottom |
| `.env.example` | `frontend/.gitignore` has `.env*`, so a frontend example would be ignored | Add `!.env.example` there |

Docs I could read: Paystack's OpenAPI spec (github.com/PaystackOSS/openapi) for plans, transactions and subscriptions; Expo StoreReview; Google Play In-App Review + testing pages. **paystack.com/docs and Apple's pages sit behind a bot check / returned no body**, so webhook details below (header, HMAC-SHA512 of the raw body, event names, source IPs, no top-level event id) are from Paystack's long-standing behaviour and must be checked against the dashboard docs in Task 6 Step 1 before the code is final.

Two findings that change "Done":
- **iOS:** `requestReview()` shows nothing in TestFlight builds (Apple; Expo's `isAvailableAsync()` is `false` there). It always shows in a development build. So: prompt verified on an iOS dev build (simulator + device); the TestFlight build is checked for "no crash, `review_prompt_requested_at` recorded".
- **Android:** the Play review card only appears for an app installed from a Play **internal testing** track by a listed tester. A dev build or sideloaded APK shows nothing. See question 2.

## Global Constraints

- Times: Africa/Lagos (UTC+1, no DST). Stored timestamps stay naive UTC like the rest of the backend.
- Sender name "InvoyQ"; no `!` in any subject line; plain, friendly copy.
- Channels: email only to `is_verified` users; push only when a token exists and the OS permission is granted.
- At most one growth message per user per Lagos calendar day (email + push of the same message count as one).
- Stop when the user has ≥1 invoice (including soft-deleted) or `now > signup + 7 days`.
- Pro price: ₦15,000/month = `1500000` kobo, NGN, interval `monthly`. USD $20 stays on the pricing page, not sold.
- Free caps unchanged: `FREE_INVOICES_PER_MONTH=100`, `FREE_EXTRACTIONS_PER_MONTH=10`. Only backend Pro state lifts them.
- Secret keys never printed or logged (including in exception messages and request logs).
- Non-production server refuses to start with `sk_live_`; any server refuses mixed test/live keys.
- iOS and Android apps: no price, no upgrade button, no link/text/instruction pointing at web checkout.
- No "Do you like InvoyQ?" pre-question. Review prompt only when `StoreReview.hasAction()` is true.
- `/v1/stats/overview` stays counts-only.

## Review Focus

1. **User verifies email at 23:50 Lagos, nudge 1 due at 23:50 next day** → it waits for the 09:00–19:00 Lagos send window and must still respect "one per day" and "stop after day 7". Test: `test_due_message_waits_for_send_window`.
2. **Paystack retries a webhook after we already processed it, or sends `charge.success` before `subscription.create`** → no double extension of `subscription_end_date`, and order doesn't matter. Test: `test_events_out_of_order_and_replayed`.
3. **User cancels, then re-subscribes before period end** → new subscription code replaces the old one; Pro continues; old `subscription.disable` arriving late must not drop the new one. Test: `test_late_disable_for_old_subscription_is_ignored`.
4. **User has invoices only via soft-deleted records, or creates one between the job's query and send** → no nudge; the send re-checks invoice count right before sending. Test: `test_invoice_created_mid_run_blocks_send`.
5. **Two cron runs overlap** → the unique index makes the second insert fail and it sends nothing. Test: `test_concurrent_runs_send_once`.

---

## Message copy (for your approval before Task 3 wires it)

Links: email buttons go to `https://invoyq.com/go/new-invoice`, a small web page that opens `invoyq://invoices/create` on a phone with the app and otherwise goes to `/dashboard/invoices/new` (universal links would need another native change). Pushes open `invoyq://invoices/create` directly. Footer on every email: *You're getting this because you signed up for InvoyQ. [Stop these emails]* (one click, no login).

UI labels in steps get checked against the real screens before wiring.

**Welcome** — sent when the email is verified (email only; push permission isn't asked yet at that point)
- Subject: `Your InvoyQ account is ready`
- Body:
  > Hi {first_name},
  >
  > Your email is confirmed, so you're all set.
  >
  > InvoyQ turns the orders you already get on WhatsApp, Instagram or SMS into proper invoices, and keeps track of who has paid.
  >
  > One thing to try now: copy a WhatsApp order, paste it into InvoyQ, and get an invoice back.
  >
  > [Create your first invoice]
  >
  > The InvoyQ team

**Nudge 1** — 24 hours after verification, only with 0 invoices
- Subject: `Your first invoice takes about a minute`
- Body:
  > Hi {first_name},
  >
  > Here's the quickest way to send your first invoice:
  >
  > 1. Copy an order from WhatsApp, the customer's message or your own reply.
  > 2. In InvoyQ, go to Invoices, tap New, then Extract with AI, and paste it.
  > 3. Check the client, items and total, then save and share the PDF.
  >
  > [screenshot: the Extract with AI sheet with a pasted order and the filled-in invoice]
  >
  > [Create an invoice]
  >
  > The InvoyQ team
- Push: title `Got a WhatsApp order?` body `Paste it into InvoyQ and get an invoice in about a minute.`

**Nudge 2** — day 3 (72 hours after verification), only with 0 invoices. Also the one-off backfill.
- Subject: `Prefer to type it in yourself?`
- Body:
  > Hi {first_name},
  >
  > The AI is optional. If you'd rather fill in an invoice yourself, it's four steps:
  >
  > 1. Go to Invoices and tap New.
  > 2. Pick a client or add a new one.
  > 3. Add each item with its quantity and price. InvoyQ works out the totals.
  > 4. Save, then download or share the PDF.
  >
  > [Create an invoice]
  >
  > The InvoyQ team
- Push: title `Prefer typing it in?` body `You can create an invoice by hand in four steps.`

---

## File structure

Backend (`backend/app/`)
- `services/growth/schedule.py` — pure rules: which message is due for a user at `now` (no I/O).
- `services/growth/messages.py` — the three messages: subjects, HTML/text bodies, push text.
- `services/growth/unsubscribe.py` — signed opt-out tokens.
- `services/push.py` — Expo Push Service client.
- `jobs/nudges.py` — the cron job and the one-off backfill (`--backfill-nudge2`).
- `repositories/message_log_repository.py`, `repositories/push_token_repository.py`.
- `api/v1/growth.py` — unsubscribe, push token register/delete, notification prefs, review-prompt endpoints.
- `services/paystack.py` — rewritten async client + key-mode guard.
- `services/subscriptions.py` — applies Paystack events/verifications to the user.
- `api/v1/payments.py` — rewritten: initialize, verify, manage, cancel, webhook.
- `scripts/create_paystack_plan.py` — creates the plan (dry-run default).
- Modified: `core/config.py`, `main.py`, `db/indexes_spec.py`, `api/v1/auth.py` (set `verified_at`), `services/plans.py` (platform-aware message), `api/v1/stats_overview.py`, `schemas/user.py`, `repositories/user_repository.py`, `.env.example`.

Web (`frontend/src/`): `app/go/new-invoice/page.tsx`, `app/unsubscribed/page.tsx`, `app/dashboard/settings/billing/page.tsx` + `components/payments/*` (rewired), `lib/api.ts`, `lib/hooks/use-payments.ts`, `.env.example`.

Mobile (`mobile/`): `services/notifications.ts`, `hooks/usePushRegistration.ts`, `services/review.ts`, `app/(tabs)/settings/index.tsx` (Rate InvoyQ + notifications toggle), `app/(tabs)/invoices/[id].tsx` (review hook), Pro badge, `app.config.ts`, `package.json`, `store-assets/release-notes-1.3.0.md`.

---

### Task 1: Branch, spec copy, config and key guard

**Files:** Modify `backend/app/core/config.py`, `backend/.env.example`, `frontend/.gitignore`; Create `backend/app/core/key_guard.py`, `backend/tests/test_key_guard.py`, `frontend/.env.example`, `docs/superpowers/specs/2026-12-02-growth-update.md`.

**Interfaces — Produces:**
- Settings: `ENV`, `PAYSTACK_SECRET_KEY`, `PAYSTACK_PUBLIC_KEY` (optional, only used for the mixed-key check), `PAYSTACK_PLAN_CODE_NGN`, `PAYSTACK_CALLBACK_URL` (default `{FRONTEND_URL}/dashboard/settings/billing/return`), `PRO_PRICE_NGN_KOBO=1500000`, `GROWTH_EMAILS_ENABLED` (default false), `PUSH_ENABLED` (default false), `EXPO_ACCESS_TOKEN` (optional), `GROWTH_SEND_WINDOW="09-19"`, `GROWTH_SHIP_DATE` (YYYY-MM-DD; users verified before it get no welcome/nudge 1).
- `check_paystack_keys(env: str, secret: str|None, public: str|None) -> None` raises `RuntimeError` with a message that never includes the key.

- [ ] **Step 0:** Delete every file under `backend/tests/` (and its `__pycache__`). Remove the `backend/tests/` line from the root `.gitignore`. Write a new `backend/tests/conftest.py`: session Motor client on `mongodb://localhost:27017`, db `invoyq_growth_test` dropped before each test; a `db` fixture; an `app_client` fixture (httpx `AsyncClient` + `ASGITransport`) with `get_database` overridden; a `make_user(**fields)` helper that inserts a user via `UserRepository` and returns `UserInDB`; and an `as_user(user)` fixture factory that overrides `get_current_user`. Nothing else. Commit with Task 1.
- [ ] **Step 1:** (branch `feat/growth-update` already exists) copy the spec text into the spec file; commit.
- [ ] **Step 2: Failing tests** in `test_key_guard.py`:
  - `check_paystack_keys("development", "sk_live_x", None)` raises, and `"sk_live_x" not in str(err)`.
  - `check_paystack_keys("production", "sk_live_x", "pk_test_y")` raises (mixed).
  - `check_paystack_keys("development", "sk_test_x", "pk_test_y")` passes; `(…, None, None)` passes (payments simply off).
  - `check_paystack_keys("production", "sk_test_x", None)` passes with a warning (test keys allowed on a prod box only if you choose; it's live keys off-prod that are refused).
  - A secret not starting with `sk_test_`/`sk_live_` raises.
- [ ] **Step 3:** Implement; call it at the top of the lifespan hook before Mongo connects. `PAYMENTS_ENABLED` becomes true only when secret key and plan code are both set.
- [ ] **Step 4:** Add every new var to `backend/.env.example` with placeholders (`sk_test_xxx`, `PLN_xxx`), drop the stale Supabase/`DATABASE_URL` block; add `!.env.example` to `frontend/.gitignore` and a `frontend/.env.example` with `NEXT_PUBLIC_API_URL`. Grep the repo to confirm no real key is tracked (`git grep -nE 'sk_(test|live)_[A-Za-z0-9]{10,}'` → nothing).
- [ ] **Step 5:** `pytest tests/test_key_guard.py -v` passes; commit.

### Task 2: Nudge schedule rules (pure)

**Files:** Create `backend/app/services/growth/schedule.py`, `backend/tests/test_growth_schedule.py`.

**Interfaces — Produces:**
- `MessageKey = Literal["welcome", "nudge1", "nudge2", "nudge2_backfill"]`
- `@dataclass UserFacts: verified_at: datetime|None; is_verified: bool; invoice_count: int; email_opt_out: bool; sent: dict[MessageKey, datetime]` (UTC send times from the log)
- `due_message(f: UserFacts, now: datetime, ship_date: date, window=(9, 19)) -> MessageKey | None`

Rules (in order): not verified or no `verified_at` → None; `invoice_count > 0` → None; `now > verified_at + 7d` → None; any message sent on the same Lagos date as `now` → None; outside window in Lagos → None; `verified_at` before `ship_date` → None (backfill is separate); welcome not in the log → welcome (normally sent inline by the verify-email request, outside the window; the job only catches one that never got claimed there); nudge1 not sent and `now ≥ verified_at + 24h` → nudge1; nudge2 not sent and `now ≥ verified_at + 72h` → nudge2. Opt-out blocks email but not the push decision (the sender handles channels).

- [ ] **Step 1: Failing tests** (all with fixed `now`):
  - `test_nudge1_due_at_24h_with_no_invoices`; `test_nothing_before_24h`.
  - `test_nudge2_due_at_72h_after_nudge1`; `test_nudge2_skipped_if_any_invoice`.
  - `test_stops_after_day_7` (verified 7d+1m ago, nothing sent → None).
  - `test_one_message_per_lagos_day` (welcome sent 23:30 UTC = 00:30 Lagos next day vs `now` same Lagos date → None).
  - `test_due_message_waits_for_send_window` (Review Focus 1): due at 22:50 Lagos → None; 09:00 Lagos → nudge1.
  - `test_users_verified_before_ship_date_get_nothing_from_schedule`.
  - `test_never_resends_a_sent_message`.
- [ ] **Step 2:** Run → fail. **Step 3:** Implement with `zoneinfo.ZoneInfo("Africa/Lagos")`. **Step 4:** Pass. **Step 5:** Commit.

### Task 3: Message log, sending, unsubscribe, welcome on verify, the job

(Wiring starts only after you approve the copy above.)

**Files:** Create `services/growth/messages.py`, `services/growth/unsubscribe.py`, `services/push.py`, `repositories/message_log_repository.py`, `repositories/push_token_repository.py`, `jobs/__init__.py`, `jobs/nudges.py`, `api/v1/growth.py`, `tests/test_nudges_job.py`, `tests/test_unsubscribe.py`; Modify `db/indexes_spec.py`, `api/v1/auth.py`, `repositories/user_repository.py`, `schemas/user.py`, `services/email.py`, `main.py`, `frontend/src/app/unsubscribed/page.tsx`, `frontend/src/app/go/new-invoice/page.tsx`, `frontend/public/email/nudge1.png`.

**Interfaces — Produces:**
- Collections: `message_log {user_id, message, channels: ["email"|"push"], status: "sent"|"skipped"|"failed", created_at}` unique on `(user_id, message)`; `push_tokens {user_id, token, platform, created_at, last_seen_at}` unique on `token`.
- User fields: `verified_at`, `growth_email_opt_out: bool`, `growth_email_opt_out_at`, `push_opt_out: bool`, `review_prompt_requested_at`, `invoice_share_count`.
- `MessageLogRepository.claim(user_id, message) -> bool` — inserts `status="sending"`; `False` on duplicate key. `mark(user_id, message, status, channels)`.
- `make_unsubscribe_token(user_id) -> str` / `read_unsubscribe_token(token) -> str|None` (HMAC-SHA256 with `SECRET_KEY`, no expiry).
- `GET` + `POST /v1/growth/unsubscribe?token=` (POST is RFC 8058 one-click; GET redirects to `/unsubscribed`). Emails carry `List-Unsubscribe` and `List-Unsubscribe-Post: List-Unsubscribe=One-Click`.
- `POST /v1/me/push-tokens {token, platform}`, `DELETE /v1/me/push-tokens/{token}`, `PATCH /v1/me` gains `growth_email_opt_out`, `push_opt_out`.
- `PushService.send(tokens, title, body, data) -> list[str]` (returns tokens to delete on `DeviceNotRegistered`).
- `run_once(db, now) -> dict[MessageKey, int]`; CLI `python -m app.jobs.nudges [--backfill-nudge2] [--dry-run]`.

Send flow per user: compute `due_message` → re-count invoices (Review Focus 4) → `claim()` (Review Focus 5) → email unless opted out → push if tokens and not `push_opt_out` → `mark()`. If both channels are unavailable, mark `skipped` (counts as "the message", so nothing retries later and the one-per-day rule holds). SMTP failure → `failed`, no retry (never double-send beats always-send).

Welcome: `verify_email` (and Google first sign-in) sets `verified_at` and sends the welcome inline through the same `claim()` path; the job picks it up if that failed before claiming.

Backfill (`--backfill-nudge2`, run once on ship day): users with `verified_at` (or `created_at` for old rows without it) in the last 14 days, 0 invoices, not opted out → claim `nudge2_backfill`, and also insert `skipped` rows for `welcome`, `nudge1`, `nudge2` so the regular schedule never sends them anything else. Nobody older is touched.

- [ ] **Step 1: Failing tests** (`test_nudges_job.py`, real Mongo, fake SMTP + fake push injected):
  - `test_welcome_sent_on_verify_once` (verify twice → one email).
  - `test_job_sends_nudge1_then_nudge2_and_stops_on_first_invoice`.
  - `test_concurrent_runs_send_once` (two `run_once` via `asyncio.gather` → one email).
  - `test_invoice_created_mid_run_blocks_send`.
  - `test_opted_out_user_gets_no_email_but_gets_push_if_allowed`; `test_push_opt_out_and_no_token_means_no_push`.
  - `test_unverified_user_gets_nothing`.
  - `test_backfill_targets_only_last_14_days_with_zero_invoices` and `test_backfill_is_idempotent` and `test_backfilled_user_gets_nothing_else`.
  - `test_device_not_registered_removes_token`.
  - `test_unsubscribe.py`: valid token flips opt-out without auth; tampered token → 400; POST one-click returns 200; email headers contain `List-Unsubscribe`; verification/password-reset emails are **not** affected by the opt-out.
- [ ] **Step 2:** Run → fail. **Step 3:** Implement. **Step 4:** Pass, plus the whole (new) suite. **Step 5:** Render each email to HTML in the scratchpad for a visual check; send nothing. **Step 6:** Commit. Cron line goes in `backend/README.md`: `*/15 * * * * cd /var/www/…/backend && ../../backend/venv/bin/python -m app.jobs.nudges >> logs/nudges.log 2>&1`.

### Task 4: Stats counts

**Files:** Modify `api/v1/stats_overview.py`; Test `tests/test_stats_overview.py`.

**Produces** in the overview response (counts only, for the requested `from`/`to`): `growth: {welcomes_sent, nudge1_sent, nudge2_sent, nudge2_backfill_sent, first_invoice_within_7d}` where the last counts users who signed up in range and whose first invoice is ≤ 7 days after signup (the existing activation numerator, exposed as a plain count).

- [ ] Failing test with seeded `message_log` rows (`sent`, `skipped`, `failed` — only `sent` counts) → implement → pass → assert the payload has no email/name keys → commit.

### Task 5: Platform-aware limit message

**Files:** Modify `services/plans.py`, call sites in `api/v1/invoices.py` and `api/v1/extraction.py`; Test `tests/test_usage_limits.py`.

**Produces:** `limit_reached_error(resource, limit, used, now=None, platform: str = "web")`. For `ios`/`android`/`mobile`: message ends after the reset date ("…They reset on 1 Jan."), no "Upgrade" sentence. Web keeps it. `GET /v1/usage` omits `payments_enabled` and any price for app platforms.

- [ ] Failing tests: same 403 with `X-Client-Platform: ios` has no "Upgrade"/"Pro"/"₦"/"$" in `message`; web still has "Upgrade to Pro". Implement → pass → commit.

### Task 6: Paystack client, plan script, subscription state

**Files:** Rewrite `services/paystack.py`; Create `services/subscriptions.py`, `scripts/create_paystack_plan.py`, `tests/test_subscriptions.py`; Modify `repositories/user_repository.py`, `db/indexes_spec.py`.

**Interfaces — Produces:**
- `PaystackClient(secret_key, base_url)` (async httpx, 15 s timeout; never logs headers): `initialize(email, plan_code, reference, callback_url, metadata) -> {authorization_url, reference}` (plan overrides amount; we still pass `amount=PRO_PRICE_NGN_KOBO` because the field is required); `verify(reference) -> dict`; `fetch_subscription(code)`; `disable_subscription(code, email_token)`; `manage_link(code) -> str`; `create_plan(name, amount, interval, currency) -> plan_code`.
- `verify_signature(raw_body: bytes, header: str|None, secret: str|None) -> bool` — HMAC-SHA512 hex, `hmac.compare_digest`, **False** when secret or header missing.
- User fields: `paystack_customer_code`, `paystack_subscription_code`, `paystack_email_token`, `subscription_status` (`active` | `non-renewing` | `attention` | `cancelled` | `completed`), `subscription_end_date` (= current paid period end), `subscription_provider="paystack"`.
- `SubscriptionService.apply_verified_charge(user, verify_data)`, `apply_event(event: dict) -> None`. Rules:
  - `charge.success` with our plan code (or verify result) → `is_pro=True`, `status=active`, `subscription_end_date = max(existing, paid_at + 1 calendar month)`; store customer code. Uses `max` so replays and out-of-order events can't shorten or double-extend.
  - `subscription.create` → store subscription code, email token, `next_payment_date` as end date (max rule).
  - `subscription.not_renew` → `status=non-renewing`, end date unchanged (grace).
  - `subscription.disable` → `status=cancelled`, end date unchanged; **ignored if its code ≠ the user's current subscription code** (Review Focus 3).
  - `invoice.payment_failed` → `status=attention`, end date unchanged; Pro drops naturally when it passes.
  - Nothing deletes data; Free caps return through the existing `is_pro_active()`.
- `paystack_events {key, event, received_at, processed_at}` unique on `key`. `key` = `event + ":" + (data.id or data.subscription_code or data.invoice_code)` because Paystack events carry no top-level id (to confirm in Step 1).
- Plan script: `python -m scripts.create_paystack_plan --name "InvoyQ Pro (NGN)" [--apply]`; dry-run prints the request body (no key); `--apply` prints only the new `PLN_…` code to put in `PAYSTACK_PLAN_CODE_NGN`. Also documents the dashboard alternative.

- [ ] **Step 1:** Check webhook details on paystack.com/docs (you or me via your browser): signature header name, event names and payload fields for the five events, retry schedule, source IPs. Adjust the names above if anything differs.
- [ ] **Step 2: Failing tests** `test_subscriptions.py`: one per event path; `test_events_out_of_order_and_replayed` (Review Focus 2); `test_late_disable_for_old_subscription_is_ignored`; `test_grace_keeps_pro_until_end_then_free` (cancel → still Pro, `now` past end → `limits_for` back to 100/10, invoices still there); `test_charge_for_other_plan_or_currency_is_ignored` (amount ≠ 1500000 or currency ≠ NGN).
- [ ] **Step 3:** Implement. **Step 4:** Pass. **Step 5:** Commit.

### Task 7: Payments API (initialize, verify, manage, cancel, webhook)

**Files:** Rewrite `api/v1/payments.py`; Modify `main.py`; Create `tests/test_payments_api.py`, `tests/test_paystack_webhook.py`, `tests/integration/test_paystack_live_test_mode.py`.

**Produces:**
- `POST /v1/payments/subscribe` (auth, web only: 403 when `X-Client-Platform` is ios/android) → `{authorization_url, reference}`. Refuses if already Pro with `active` status. Reference `inq_<uuid>` stored in `payment_attempts`.
- `GET /v1/payments/verify/{reference}` (auth) → server calls Paystack verify, checks reference belongs to the user, amount 1500000, currency NGN, plan matches; applies `apply_verified_charge`; returns subscription summary. The query string's status is never read.
- `GET /v1/payments/subscription` → `{plan, status, current_period_end, next_charge_date, cancel_at_period_end}`.
- `POST /v1/payments/subscription/cancel` → `disable_subscription(code, email_token)`; status `non-renewing`-style "cancelled, Pro until X".
- `GET /v1/payments/subscription/update-card` → `{url}` from `manage_link`.
- `POST /v1/payments/webhook/paystack` → read raw body, verify signature **first** (401 on failure, nothing parsed), insert `paystack_events` key (duplicate → 200 immediately), schedule processing with `BackgroundTasks`, return 200. Rate limiter exempt; no auth.

- [ ] **Step 1: Failing tests** with a fake `PaystackClient`: bad/missing signature → 401 and no DB writes; valid signature → 200 and event stored; replay → 200, processed once; tampered body with old signature → 401; app platform → 403 on subscribe; verify with someone else's reference → 404; verify where Paystack says `abandoned` → no Pro; response time of webhook doesn't wait on processing.
- [ ] **Step 2–4:** Run → implement → pass.
- [ ] **Step 5:** Integration test (skipped unless `PAYSTACK_SECRET_KEY` starts with `sk_test_`; it asserts that before any call): initialize against the real test API and check an `authorization_url` comes back; verify an unknown reference fails cleanly.
- [ ] **Step 6:** Commit.

### Task 8: Web upgrade and manage plan

**Files:** Modify `frontend/src/lib/api.ts`, `lib/hooks/use-payments.ts`, `components/payments/upgrade-modal.tsx`, `components/payments/subscription-card.tsx`, `app/dashboard/settings/billing/page.tsx`, `app/dashboard/extract/page.tsx`; Create `app/dashboard/settings/billing/return/page.tsx`; Modify `types/api.ts`.

**Produces:** "Upgrade to Pro" (₦15,000/month) → `subscribe` → `window.location = authorization_url`. Return page reads `reference` from the URL, calls `verify` (shows "Confirming your payment…", polls `/subscription` up to ~30 s for the webhook if verify says pending), then routes to billing. Billing shows status, next charge date, "Cancel subscription" (confirm dialog: "You keep Pro until {date}"), and "Update card" (opens Paystack link in a new tab). USD $20 on the landing pricing stays as is, with no buy button for USD.

- [ ] `npm run lint` and `npx tsc --noEmit` and `npm run build` pass. Commit.

### Task 9: Mobile — push registration, Pro badge, no upgrade surface

**Files:** Modify `mobile/package.json` (`npx expo install expo-notifications expo-store-review`), `app.config.ts` (notifications plugin, `ios.appStoreUrl`, `android.playStoreUrl`, `runtimeVersion: { policy: "appVersion" }`, `version: "1.3.0"`), `app/_layout.tsx`; Create `services/notifications.ts`, `hooks/usePushRegistration.ts`, `components/ui/ProBadge.tsx`; Modify settings, dashboard header, `services/api/user.ts`, `types/`.

**Produces:**
- Permission is requested only after the first successful create (client, product, invoice, extraction, expense) and never on first launch; stored flag `push_permission_asked` so it's asked once. Granted → register Expo token with backend; denied → nothing. Logout → `DELETE` the token.
- Notification tap with `data.url = "invoyq://invoices/create"` routes to `/(tabs)/invoices/create`.
- Settings: "Tips and reminders" toggle (`push_opt_out` + email opt-out shown as one switch "Tips by email"; both PATCH `/v1/me`).
- Pro badge in settings/profile header when `is_pro_active`; `UsageCard` already hides for Pro.
- Audit: `grep -rniE "upgrade|₦|\$20|price|checkout|invoyq\.com/dashboard/settings/billing" app components hooks` shows nothing user-facing about buying Pro.

- [ ] `npm run type-check` and `npm run lint` pass. Commit.

### Task 10: In-app review

**Files:** Create `backend/tests/test_review_prompt.py`, `mobile/services/review.ts`; Modify `api/v1/growth.py`, `mobile/app/(tabs)/invoices/[id].tsx`, `mobile/app/(tabs)/settings/index.tsx`.

**Interfaces — Produces:**
- `should_request_review(share_count: int, last_requested_at: datetime|None, now) -> bool` = `share_count >= 3 and (last_requested_at is None or now - last_requested_at >= 90 days)`.
- `POST /v1/me/invoice-shared` → increments `invoice_share_count`, returns `{request_review: bool}`.
- `POST /v1/me/review-prompt` → sets `review_prompt_requested_at = now` (records the request only).
- Mobile `maybeRequestReview(result)`: called only after `Sharing.shareAsync` / `printAsync` resolves without throwing; if offline or the call fails → nothing; if `request_review` and `await StoreReview.hasAction()` → wait ~1 s (sheet fully dismissed) → `requestReview()` → `POST /review-prompt`. Never in the `catch` path; never from a button.
- Settings "Rate InvoyQ" row → `Linking.openURL` of `https://apps.apple.com/app/id<APP_STORE_ID>?action=write-review` (iOS) / `https://play.google.com/store/apps/details?id=com.invoyq.app` (Android). App Store id from `EXPO_PUBLIC_APP_STORE_ID`.

- [ ] **Step 1: Failing tests:** 1st and 2nd share → false; 3rd → true; after recording, 4th share → false; 89 days later → false; 90 days later → true; endpoint requires auth; first-launch user with 0 shares → false.
- [ ] **Step 2–4:** Run → implement → pass. Mobile type-check + lint. Commit.

### Task 11: Verification and release prep

- [ ] Backend: `pytest` (whole suite; compare with the baseline from Task 3), `ruff`-free (no linter configured; run `python -m compileall app`).
- [ ] Web: lint, type check, build.
- [ ] Mobile: type-check, lint, `npx expo-doctor`.
- [ ] Test-mode Pro on the web: backend + frontend locally with test keys; a tunnel so Paystack's test webhooks reach the local backend (question 3); buy with Paystack's published test card; check `charge.success` + `subscription.create` arrive and the user is Pro with caps lifted; **renewal**: replay a signed `charge.success`/`invoice.update` for the next period with a local script (`scripts/replay_paystack_event.py`, test key only) and, for a real one, a second test plan with interval `daily` so Paystack itself renews within 24 h; **failed renewal**: signed `invoice.payment_failed` → still Pro until end date, then Free after moving the clock; **cancel** from the billing page → `subscription.disable` → Pro until period end.
- [ ] Review prompt on devices: out of scope here (user tests Android; no mobile builds). Add a "1.3.0 adds expo-notifications + expo-store-review; runtimeVersion reset" note to `mobile/TODO-native-release.md`.
- [ ] Update `CLAUDE.md` (payments connected, nudges job, new endpoints). Final whole-branch review. Stop: no push, no deploy, no submit.

---

## Self-review notes

- Spec coverage: every bullet of decisions 1–3 maps to Tasks 1–11; "Supabase" maps to MongoDB collections.
- Done criteria I can't meet literally: TestFlight review prompt (Apple doesn't show it there) and an Android prompt from a dev build (Play shows it only for Play-installed builds). Alternatives above.
- Things you'll do outside the code: add the cron line on the VPS, set FCM (Android) + APNs (iOS) credentials in EAS for push, register the webhook/callback URLs in the Paystack dashboard:
  - Test webhook: `https://<tunnel-or-staging>/v1/payments/webhook/paystack`; live: `https://api.invoyq.com/v1/payments/webhook/paystack` (confirm your API host).
  - Test callback: `http://localhost:3000/dashboard/settings/billing/return`; live: `https://invoyq.com/dashboard/settings/billing/return`.
