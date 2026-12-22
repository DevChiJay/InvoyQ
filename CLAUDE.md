# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

InvoyQ (a.k.a. InvoYQ / InvoIQ in some files) is an invoice, inventory, client and expense manager with AI extraction of invoice data from chat text/screenshots. It is a monorepo of three independent apps with no shared workspace tooling:

- `backend/` — FastAPI + MongoDB (Motor, async) API
- `frontend/` — Next.js 15 (App Router) web app, TypeScript, Tailwind, shadcn/ui
- `mobile/` — Expo / React Native (expo-router) app. `STANDARD-IMPLEMENTATION-FOR-NEW-APPS.md` documents its conventions (safe-area insets, KeyboardAvoidingView, offline-first networking with NetInfo + React Query); follow it for mobile UI work.

`app-settings/` holds Expo `app.json`/`eas.json` configs; `tester.rest` has sample HTTP requests; `test_*_seed.json` (untracked) are seed data.

## Commands

Backend (run from `backend/`; needs a local MongoDB and `.env` copied from `.env.example`):
```bash
python -m venv venv && source venv/bin/activate && pip install -r requirements.txt
uvicorn app.main:app --reload          # API on :8000, docs at /docs
pytest                                  # all tests
pytest tests/test_auth.py::test_name    # single test
```
Tests hit a real MongoDB at `mongodb://localhost:27017` (db `invoiq_test`, see `tests/conftest.py`) — they are not mocked. They need `pytest-asyncio` (in `requirements.txt`; `pytest.ini` sets auto mode). Some older expense/product/auth tests were already failing before the plan-limit work.

Frontend (from `frontend/`): `npm run dev`, `npm run build`, `npm run lint`. There is no test script (the root README's `npm test` does not exist). API base URL is `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).

Mobile (from `mobile/`): `npx expo start`, `npm run type-check`, `npm run lint`, `npm run build:ios|android` (EAS). API base URL is `EXPO_PUBLIC_API_BASE_URL`.

## Backend architecture

Layering: `app/api/v1/*` (routers) → `app/repositories/*` (Mongo access) → `app/schemas/*` (Pydantic models). Routers are registered in `app/main.py`; `app/dependencies/auth.py` provides `get_current_user` (JWT; tests override it).

- **Repositories** extend `BaseRepository` (`repositories/base.py`), which serializes Python types for BSON: `Decimal` → `str` (precision preserved), `date` → `datetime`. Money is therefore stored as strings — don't assume numeric Mongo types or sort/aggregate on them naively.
- **IDs** are Mongo ObjectIds exposed as strings in all API responses (the project was migrated from Postgres/SQLAlchemy; `README`/`.env.example` still contain stale PostgreSQL/`DATABASE_URL` references, and the README points to `backend/db/indexes_spec.py` but it lives at `app/db/indexes_spec.py`).
- **Indexes** are declared in `app/db/indexes_spec.py` and created on startup by `create_all_indexes` in the lifespan hook.
- **Transactions**: `app/utils/transactions.py` wraps Mongo sessions (`transaction_session`, `with_transaction` with retry) for multi-document operations such as invoice creation + stock decrement. Requires a replica set.
- **Extraction**: `services/openai_extractor.py` calls OpenAI chat completions with a JSON-only system prompt (extracts jobs, deadlines, client and sender details, amount, status, confidence). `api/v1/extraction.py` exposes it, including a free/unauthenticated demo endpoint used by the landing page. Model comes from `EXTRACTOR_MODEL`, key from `OPENAI_API_KEY`.
- **Other services**: `email.py` (SMTP, verification/reminders), `paystack.py` (payments & subscriptions; Stripe was removed), `storage.py` (local or remote file storage via `STORAGE_PROVIDER`).
- `core/rate_limiter.py` is an in-memory per-IP limiter — single-instance only.
- CORS is `*` unless `ENV=production`, in which case only `invoyq.com` origins are allowed.
- Admin endpoints live under `api/v1/admin/`; the frontend has matching `/admin` routes. Granting Pro there (single or `POST /bulk-pro`, or `backend/scripts/grant_pro.py`, dry-run by default) writes the same subscription fields a paid plan would, with an optional end date.
- **Plan limits** (`services/plans.py`): Free = `FREE_INVOICES_PER_MONTH` (100) and `FREE_EXTRACTIONS_PER_MONTH` (10) per calendar month (UTC). Usage is an atomic counter in the `usage` collection, one document per user and month, refunded if the operation fails; it is not a recount, so deleting invoices does not hand the allowance back. `is_pro_active()` treats a subscription past its `subscription_end_date` as Free. `/extract-job-details` requires sign-in. `GET /v1/usage` reports usage and limits; limit hits are HTTP 403 `{code: "limit_reached", message, ...}`.
- **Payments** (`api/v1/payments.py`, mounted at `/v1/payments`, Paystack NGN monthly plan `PAYSTACK_PLAN_CODE_NGN`, ₦15,000 = `1500000` kobo): `POST /subscribe` (web only, 403 for app platforms via `client_platform_for_limits`; 409 while a stored Paystack subscription is `active`/`attention` (double-charge guard) and 409 + the open `authorization_url` for a checkout started in the last 10 min; reference `inq_<uuid>` stored in `payment_attempts`, metadata `{user_id, purpose: "pro_subscription"}`), `GET /verify/{reference}` (reference must be the caller's, else 404; asks Paystack, never the query string; 202 `{status: "pending"}` while unfinished), `GET /subscription` (`next_charge_date` is Paystack's own `next_payment_date`, kept on the user as `subscription_next_payment_date`; falls back to end date minus the 1-day buffer when unknown or stale; null once cancelled/non-renewing), `POST /subscription/cancel` (status `cancelled`, Pro until the end date), `GET /subscription/update-card` (manage link), `POST /webhook/paystack` (raw body signature check first → 401; then `BackgroundTasks` → `SubscriptionService.apply_event`, which dedupes in `paystack_events`; failures are kept in `paystack_events_failed`; recover with `scripts/apply_failed_paystack_event.py KEY --apply` (any key mode) or, test only, `replay_paystack_event.py --failed-key`; no auth, no rate limit). Pro state rules live in `services/subscriptions.py`; a failed renewal never extends the end date. `PAYMENTS_ENABLED` is true only with secret key + plan code; when false, `POST /subscribe`, `GET /verify/{reference}`, `POST /subscription/cancel` and `GET /subscription/update-card` return 503 `{"detail": "Payments are not available"}`. `GET /subscription` and the webhook are not gated. Webhook URL `https://<api-host>/v1/payments/webhook/paystack`, callback `https://invoyq.com/dashboard/settings/billing/return` (default from `FRONTEND_URL`). Plan: `scripts/create_paystack_plan.py` or the dashboard; `scripts/replay_paystack_event.py` replays a signed test event. `pytest -m paystack_live` hits the real test API (excluded by default). Setup details in `backend/README.md`.
- **Payment links** (spec `docs/specs/payment-links.md`; logic in `services/invoice_payments.py`; off unless `PAYMENT_LINKS_ENABLED=true` and a Paystack secret key is set): clients pay an invoice through Paystack straight into the vendor's bank. InvoyQ never holds the money: checkout always sends the vendor's `subaccount`, `bearer: "subaccount"` and an explicit `transaction_charge` (Free: `PAYMENT_LINK_FEE_PERCENT` capped at `PAYMENT_LINK_FEE_CAP_KOBO`; Pro: 0), and no connected subaccount means no checkout. NGN only.
  - `api/v1/payouts.py` (`/v1/payouts`, signed in): bank list, account-name resolve, connect / disconnect, "Payment received" notices. Only the last 4 digits of the account number are stored; a change emails the vendor.
  - `api/v1/pay.py` (`/v1/pay/{token}`, public, rate-limited): summary without contact details, `/opened`, `/checkout` (the server works out the balance; reopens a recent unpaid checkout), `/status` (asks Paystack after the return). Web page: `frontend/src/app/pay/[token]`, noindex, no analytics or chat scripts.
  - References are `INVPAY-<hex>`, stored in `invoice_payments`. The existing webhook routes those to `InvoicePaymentService.settle`, which verifies with Paystack (status, reference, currency, amount, subaccount; otherwise `mismatch` and the invoice is untouched) and applies it in one atomic update, so webhook, retry and return page together count once. A temporary failure answers 503 so Paystack retries.
  - Paid amounts are integer kobo (`amount_paid_kobo`, `payments[]`), never settable through invoice create/update. "Part-paid" is the computed `payment_state`, **not** a `status`: older apps only know draft/sent/paid/overdue/cancelled.
  - The app shows the InvoyQ fee but must never mention Pro or upgrading.
  - Events `payouts_connected`, `pay_link_opened`, `payment_succeeded` go to `product_events`; `/v1/stats/overview` reports counts as `payment_links`.
- **Key guard** (`core/key_guard.py`, run at startup): refuses a live Paystack secret key unless `ENV=production`, any key not `sk_test_`/`sk_live_`, and mixed test/live secret + public keys. Messages never print a key.
- **Growth messages** (welcome email, first-invoice nudges 1 and 2; copy in `services/growth/messages.py`, rules in `services/growth/schedule.py`): run by the cron job `python -m app.jobs.nudges` every 15 min (`--dry-run` prints counts and claims nothing; `--backfill-nudge2` is the one-off ship-day run for older users). Nothing sends unless `GROWTH_EMAILS_ENABLED=true`. Push code exists (`PUSH_ENABLED`, `EXPO_ACCESS_TOKEN`) but stays off: the app no longer registers push tokens. Only in the `GROWTH_SEND_WINDOW` (default `09-19`, Africa/Lagos), at most one message per user per Lagos day, stops at the first invoice (soft-deleted count) or 7 days after verification; users verified before `GROWTH_SHIP_DATE` get no welcome/nudge 1. Each send is claimed first in `message_log`, whose unique (user, message) index makes overlapping runs send once; a failed send is never retried. The welcome is also sent inline after verification / first Google sign-in. Email only to verified users who haven't opted out (`growth_email_opt_out`, `push_opt_out`, both PATCHable via `/v1/me`); every email has a "Stop these emails" link: `GET /v1/growth/unsubscribe` redirects to the web `/unsubscribe` page, whose button POSTs the same URL (also the RFC 8058 one-click target; the signed token needs no login). Push tokens would live in `push_tokens` (`POST /v1/me/push-tokens`, `DELETE /v1/me/push-tokens/{token}`); the current app doesn't call them. `GROWTH_NUDGE1_IMAGE_URL` (default empty) adds the Extract with AI screenshot to nudge 1; no `<img>` while it is unset.
- **Review prompt**: the app POSTs `/v1/me/invoice-saved` after each invoice it creates (once the success alert is dismissed); the response `request_review` is true on the 3rd invoice (`invoice_saved_count`), then at most every 90 days (`services/growth/review.py`). The app then calls `StoreReview.requestReview()` only if `hasAction()` and the app is still active, and records it with `POST /v1/me/review-prompt`.
- **Signup tracking**: `registration_source` is `web` / `ios` / `android`, taken from the `X-Client-Platform` header (`app/utils/platform.py`; the app always sends it). Older app builds produced `mobile`, which is kept as is. `referral_source` (+ `referral_source_other` free text for `other`) stores "How did you hear about InvoyQ?". The app sets it at register, or later via `PATCH /v1/me` for Google signups.
- `GET /v1/stats/overview?from=&to=` (polled by an external agent; needs `Authorization: Bearer $STATS_API_TOKEN`, checked by `require_stats_token` in `dependencies/auth.py`, which returns 503 when the env var is unset and 401 for a bad token; rate-limited 30/min per IP; `api/v1/stats_overview.py`) must stay counts-only (no emails, names or referral free text). It reports totals, new users by platform and referral source, 7-day activation (a first invoice within 7 days of signup; users still inside that window count as `pending` and are left out of the rate), invoices, extractions and Pro.
- `GET /v1/stats/trend` (charts) and `status_counts` on `/v1/stats/monthly` back the stats page.
- **Product SKUs**: `sku` is optional on create; when omitted or blank the repository assigns `PROD-` + the next number after the user's highest `PROD-<n>` (soft-deleted products included, so numbers aren't reused; `ProductRepository.next_sku`), retrying on a concurrent duplicate. `GET /v1/products/next-sku` previews it for form prefill. SKUs are editable via PUT.
- List endpoints for invoices/clients are capped at 500 items per response.

## Frontend architecture

- App Router under `src/app`: marketing pages (landing, `how-to-use`, `invoice-generator`, `contact`, legal), `(auth)` route group, `dashboard/*` (clients, invoices, products, expenses, payments, stats, extract, settings), and `admin/*`.
- All backend calls go through the axios instance and typed functions in `src/lib/api.ts` (token read from `localStorage` `access_token`, injected via request interceptor); response/request types are in `src/types/api`. Data fetching uses TanStack Query hooks in `src/lib/hooks/`.
- `src/lib/extraction-transformer.ts` maps the backend extraction response into invoice form data; `src/components/demo/*` is the unauthenticated extraction demo.
- UI primitives are shadcn/ui in `src/components/ui` (config in `components.json`); `@/` aliases `src/`.
- Umami analytics is wired in the root layout.

## Mobile architecture

expo-router in `mobile/app` with `(auth)` and `(tabs)` groups; API clients in `mobile/services/api`, token/secure storage in `mobile/services/storage`, plus `hooks/`, `components/`, `types/`, `utils/`. `mobile/ios` and `mobile/android` are committed native projects.
