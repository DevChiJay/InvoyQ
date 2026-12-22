# InvoyQ: invoices that collect the money (payment links) — spec + build prompt

Start: Tue 22 Dec. Target: ship by Mon 28 Dec (light over Christmas). Mobile goes out as an OTA update on 1.4.0 unless a new native library turns out to be needed; only then is it a 1.5.0 store release.
Where: Claude Code desktop, the InvoyQ repo (FastAPI backend, Next.js web, React Native app). Start the session with /plan. Tools to add: none (Paystack API over HTTPS; test keys first).

> **Changed 22 Dec 2026:** Paystack doesn't let our account create subaccounts through the API yet. Vendors
> submit their bank details, Devchi creates the subaccount in the Paystack dashboard and attaches its code in
> Admin > Payouts. This replaces "create the subaccount" in step 1 of the scope; the rest stands.

## Why
Getting paid faster is the most useful thing an invoice can do. Every invoice should be able to collect its own money.

## How the money moves (important)
InvoyQ never holds a vendor's money. Each vendor gets a Paystack **subaccount** that settles straight to their own bank. Payments are initialised on Devchi Digital Ltd's Paystack account with the vendor's `subaccount`, so Paystack splits each payment: the vendor's share goes to their bank, Devchi's fee (if any) stays on the main account. Paystack is the licensed party. This keeps us out of the "payment provider" problem.

## Scope (v1)
1. **Connect payouts (vendor, once):** Settings › Get paid. Pick bank, enter account number, Paystack resolves the account name, vendor confirms. Create the subaccount (`POST /subaccount`), save `subaccount_code`. Show the resolved name clearly: Paystack is not liable for payouts to a wrong account.
2. **Pay now on every invoice:** for vendors with payouts connected, unpaid invoices get a public pay link (on the invoice web page, in the PDF as a link/QR, and in the WhatsApp share text: "Pay securely here: <link>").
3. **Checkout:** the link opens a light public page (invoice summary + Pay button). Pay calls `POST /transaction/initialize` with the balance due, the customer email (ask if missing), `subaccount`, and a unique `reference` tied to the invoice. Redirect to Paystack's `authorization_url`.
4. **Confirm:** webhook `charge.success` (verify `x-paystack-signature`), then verify the transaction server-side and check amount, currency and reference before marking anything. Idempotent by reference. Record the payment on the invoice (part-paid or paid), update status, and notify the vendor (push/in-app; email if set).
5. **Receipt:** the customer gets Paystack's receipt; the invoice page shows "Paid" with date.

## Devchi's fee (decide before building, default below)
- Free plan: small fee via `transaction_charge` (flat, in kobo) or `percentage_charge`. Default proposal: 1% capped at ₦1,000 per payment.
- Pro: no Devchi fee. This makes "collect payments without the fee" the reason to go Pro.
- Paystack's own fee: `bearer: "subaccount"` so the vendor pays it, shown clearly in Settings.

## Out of scope
Refunds, payouts/transfers, USD, holding funds, card storage, partial-payment plans beyond "pay the balance due". Pro upgrade stays web-only (no in-app purchase UI). Customer payments for real goods and services are not app-store digital purchases, but keep the pay page on the web, opened in the browser, to stay clear.

## Done means
Test mode end to end on web and both apps: connect payouts, share an invoice, pay with a Paystack test card, webhook marks it paid, vendor sees it. Live keys only in the production env, never in chat or git. Log events for: payouts connected, pay link opened, payment succeeded (for Product Pulse).

---

## Build prompt (paste after /plan)

Read the repo's CLAUDE.md and this spec (copy it into docs/specs/payment-links.md first). Plan before you edit: list the backend models and endpoints, the webhook, the web pages and the app screens you'll touch, and wait for my OK.

Build "invoices that collect the money" as specced: Paystack subaccount per vendor (Settings › Get paid with bank list and account-name resolve), a public pay page per unpaid invoice, transaction initialise with the vendor's subaccount and an invoice-bound reference, a signed and verified charge.success webhook that is idempotent and checks amount and reference before marking the invoice paid or part-paid, vendor notification, and the pay link in the invoice page, PDF and WhatsApp share text. Devchi fee: Free plan via transaction_charge as configured in env (default 1% capped at ₦1,000), Pro plan no fee; bearer subaccount. InvoyQ must never hold vendor funds. Use Paystack test keys from the dev env. Match the v1.4 design tokens in design/refresh/. Add tests for the webhook (bad signature, duplicate event, wrong amount). Done means lint, type checks, tests and the web build pass and the test-mode flow works end to end. Mobile: keep this a JS-only change so it can ship as an OTA update to 1.4.0 users. Use only native modules already in the app (open the pay page in the browser with what's already installed, generate the QR on the backend). Do not change the app version or runtimeVersion. In the plan, tell me if anything truly needs a new native library, and let me decide before adding it. Don't publish anything.
