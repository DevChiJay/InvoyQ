# InvoIQ Backend API

AI-powered invoice and client management system backend built with FastAPI, Motor (async MongoDB driver), and MongoDB.

## 🚀 Features

- **Authentication**: JWT-based user registration and login with email verification
- **Client Management**: CRUD operations for client records
- **Invoice Management**: Create, update, delete, and track invoices with items
- **Product Catalog**: Manage products with SKU tracking, stock levels, and pricing
- **Expense Tracking**: Track business expenses with categories, tags, and period-based aggregation
- **AI Extraction**: Extract job details from chat screenshots or text using OpenAI
- **PDF Generation**: Generate professional invoice PDFs
- **Payment Integration**: Paystack subscription management ($20/month or ₦15,000/month)
- **Pro Features**: Subscription-based premium features
- **Period Filters**: Week/month/year filtering for expenses and analytics

## 📋 Prerequisites

- Python 3.9+
- **MongoDB 4.4+** (local installation or MongoDB Atlas)
- OpenAI API key (for extraction features)
- Paystack API key (for payment features)

## 🛠️ Installation

### MongoDB Setup

1. **Install MongoDB locally** (option 1)
   ```bash
   # macOS
   brew tap mongodb/brew
   brew install mongodb-community@7.0
   brew services start mongodb-community@7.0
   
   # Ubuntu/Debian
   sudo apt-get install -y mongodb-org
   sudo systemctl start mongod
   
   # Windows
   # Download and install from https://www.mongodb.com/try/download/community
   ```

2. **Or use MongoDB Atlas** (option 2 - free tier available)
   - Create account at https://www.mongodb.com/cloud/atlas
   - Create a free cluster
   - Get connection string (looks like: `mongodb+srv://username:password@cluster.mongodb.net/`)

### Backend Setup

1. **Clone and navigate to backend directory**
   ```bash
   cd backend
   ```

2. **Create and activate virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Create environment file**
   ```bash
   cp .env.example .env
   ```

5. **Configure environment variables** (see Environment Variables section)

6. **Run the application**
   ```bash
   uvicorn app.main:app --reload
   ```

The API will be available at `http://localhost:8000`

**Auto-Indexing**: MongoDB indexes are created automatically on first database connection. Check logs for index creation confirmation.

## 🔧 Environment Variables

Create a `.env` file in the backend directory with the following variables:

### Core Settings
```env
SECRET_KEY=your-secret-key-here-min-32-chars
APP_BASE_URL=http://localhost:8000
```

### MongoDB Database
```env
# Local MongoDB
MONGODB_URL=mongodb://localhost:27017
MONGODB_DB_NAME=invoiq

# MongoDB Atlas (Cloud)
# MONGODB_URL=mongodb+srv://username:password@cluster.mongodb.net/
# MONGODB_DB_NAME=invoiq
```

### AI Extraction
```env
EXTRACTOR_PROVIDER=openai
OPENAI_API_KEY=your-openai-api-key
```

### Storage
```env
STORAGE_PROVIDER=local
STORAGE_LOCAL_DIR=./generated
```

### Payment Providers
```env
PAYSTACK_SECRET_KEY=sk_test_xxx          # sk_live_ only on production
PAYSTACK_PUBLIC_KEY=pk_test_xxx          # only used for the mixed test/live key check
PAYSTACK_PLAN_CODE_NGN=PLN_xxx           # the NGN 15,000/month plan (see "Paystack setup" below)
PAYSTACK_BASE_URL=https://api.paystack.co
# PAYSTACK_CALLBACK_URL defaults to $FRONTEND_URL/dashboard/settings/billing/return
# PAYMENTS_ENABLED is true only when the secret key and plan code are both set
```

### Email (for verification emails)
```env
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=noreply@invoiq.com
```

## 📚 API Documentation

### Authentication Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/v1/auth/register` | Register new user | No |
| POST | `/v1/auth/login` | Login user | No |
| GET | `/v1/auth/verify-email` | Verify email with token | No |
| POST | `/v1/auth/resend-verification` | Resend verification email | No |
| POST | `/v1/auth/google` | OAuth login with Google | No |

### User Management

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/v1/users/me` | Get current user | Yes |
| PUT | `/v1/users/me` | Update user profile | Yes |
| POST | `/v1/users/me/avatar` | Upload avatar | Yes |
| POST | `/v1/users/me/company-logo` | Upload company logo | Yes |

### Client Management

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/v1/clients` | List all clients | Yes |
| POST | `/v1/clients` | Create new client | Yes |
| GET | `/v1/clients/{id}` | Get client details | Yes |
| PUT | `/v1/clients/{id}` | Update client | Yes |
| DELETE | `/v1/clients/{id}` | Delete client | Yes |

### Invoice Management

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/v1/invoices` | List invoices with filters | Yes |
| POST | `/v1/invoices` | Create invoice manually | Yes |
| GET | `/v1/invoices/{id}` | Get invoice details | Yes |
| PUT | `/v1/invoices/{id}` | Update invoice | Yes |
| DELETE | `/v1/invoices/{id}` | Delete invoice | Yes |
| POST | `/v1/invoices/{id}/status` | Change status by action: `share`, `undo_share`, `mark_paid`, `mark_unpaid`, `cancel`, `reopen` | Yes |

### Product Catalog

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/v1/products` | List products (search, filter, sort) | Yes |
| POST | `/v1/products` | Create product | Yes |
| GET | `/v1/products/{id}` | Get product details | Yes |
| PUT | `/v1/products/{id}` | Update product | Yes |
| DELETE | `/v1/products/{id}` | Soft delete product | Yes |
| POST | `/v1/products/{id}/adjust-quantity` | Adjust stock quantity | Yes |

**Product Query Parameters:**
- `search` - Search by name, SKU, or description
- `is_active` - Filter by active status (true/false)
- `sort_by` - Sort field (name, sku, price, quantity, created_at)
- `sort_order` - Sort direction (asc/desc)
- `limit` / `offset` - Pagination

### Expense Tracking

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/v1/expenses` | List expenses with filters | Yes |
| POST | `/v1/expenses` | Create expense | Yes |
| GET | `/v1/expenses/{id}` | Get expense details | Yes |
| PUT | `/v1/expenses/{id}` | Update expense | Yes |
| DELETE | `/v1/expenses/{id}` | Delete expense | Yes |
| GET | `/v1/expenses/categories` | Get unique categories | Yes |
| GET | `/v1/expenses/summary` | Get category summary | Yes |

**Expense Query Parameters:**
- `category` - Filter by category
- `date_from` / `date_to` - Date range filter
- `period` - Period filter (week/month/year)
- `reference_date` - Reference date for period filter
- `tags` - Filter by tags (comma-separated)
- `limit` / `offset` - Pagination

**Expense Summary Response:**
```json
{
  "summaries": [
    {
      "category": "travel",
      "total_amount": "80000.00",
      "count": 2
    }
  ],
  "grand_total": "95000.00",
  "period_start": "2024-01-01",
  "period_end": "2024-01-31"
}
```

### AI Extraction

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/v1/extract-job-details` | Extract data from text/image | No |

### Payments & Subscriptions

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/v1/payments/subscribe` | Start Paystack checkout → `{authorization_url, reference}` (web only; 403 for the apps; 409 if a Paystack subscription is `active`/`attention` or Pro is active; 409 with the open checkout's `authorization_url` if one was started in the last 10 minutes) | Yes |
| GET | `/v1/payments/verify/{reference}` | Verify with Paystack after the return redirect; grants Pro. 202 `{status: "pending"}` while Paystack is still processing | Yes |
| GET | `/v1/payments/subscription` | `{plan, status, current_period_end, next_charge_date, cancel_at_period_end, has_open_subscription}` | Yes |
| POST | `/v1/payments/subscription/cancel` | Stop renewals; Pro lasts until the paid period ends | Yes |
| GET | `/v1/payments/subscription/update-card` | `{url}` of Paystack's manage page (web only) | Yes |
| POST | `/v1/payments/webhook/paystack` | Paystack webhook (HMAC-SHA512 signature checked first; 401 if bad) | No |

When payments are off (`PAYMENTS_ENABLED` false) subscribe/verify/cancel/update-card return
503 `{"detail": "Payments are not available"}`. The query string Paystack appends to the
callback (`?trxref=&reference=`) is never trusted; verify always asks Paystack.

A user whose subscription is `non-renewing` or `cancelled` may subscribe again before their
paid period ends. The new subscription's period starts from the new payment; the remaining
days of the old one are not added.

#### Paystack setup

1. **Plan**: `python -m scripts.create_paystack_plan --name "InvoyQ Pro (NGN)"` (dry run), then
   add `--apply` (test key) or `--apply --live`. Or in the Paystack dashboard: Products → Plans →
   Create plan, NGN 15,000, interval Monthly. Put the `PLN_...` code in `PAYSTACK_PLAN_CODE_NGN`.
   Test and live plans have different codes.

   **Renewals must charge exactly `PRO_PRICE_NGN_KOBO` (1500000 kobo, NGN 15,000).** A charge
   only grants Pro when its amount equals that price, in NGN, on our plan. Do not turn on
   "pass transaction fees to customers" in Paystack and do not change the plan amount without
   changing `PRO_PRICE_NGN_KOBO` too: a charge for any other amount is ignored (logged as "not
   a Pro charge") and the customer pays without getting Pro.
2. **Webhook URL** (Paystack dashboard → Settings → API Keys & Webhooks):
   - test: `https://<tunnel-or-staging>/v1/payments/webhook/paystack`
   - live: `https://<api-host>/v1/payments/webhook/paystack`
3. **Callback URL** (sent with each checkout; override with `PAYSTACK_CALLBACK_URL`):
   - test: `http://localhost:3000/dashboard/settings/billing/return`
   - live: `https://invoyq.com/dashboard/settings/billing/return`

**Recovering a webhook that failed to process.** The webhook answers Paystack 200 before
processing, so Paystack does not retry a failure. A failed event is kept in the
`paystack_events_failed` collection (`key`, `event`, `data`, `error_type`, `created_at`) and
logged as `Paystack event <key> processing failed (<ErrorType>)`. After fixing the cause, apply
it directly against the configured database (works with test or live keys, no signing):

```bash
python -m scripts.apply_failed_paystack_event <key>            # dry run: event, key, user id
python -m scripts.apply_failed_paystack_event <key> --apply    # apply_event, then resolved_at
```

Applying is idempotent (the usual `paystack_events` dedupe applies). On a test-key server you
can instead re-send it through the webhook with
`python -m scripts.replay_paystack_event --failed-key <key> <webhook-url>` (signs with an
`sk_test_` key only; sets `replayed_at` on a 2xx answer).

Simulate a renewal or failed renewal against a running server with
`python -m scripts.replay_paystack_event <event.json> <webhook-url>` (signs with the configured
`sk_test_` key only; prints the HTTP status). `pytest -m paystack_live` runs the live test-mode
check (needs an `sk_test_` key and `PAYSTACK_PLAN_CODE_NGN`); the default `pytest` excludes it.

### Payment links (clients pay invoices online)

Off until `PAYMENT_LINKS_ENABLED=true`. Money goes to the vendor's bank through a Paystack
subaccount; only the InvoyQ fee stays on the main account.

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/v1/payouts` | Status (`not_set_up`, `pending`, `active`, `needs_fixing`) and fee text | Yes |
| GET | `/v1/payouts/banks` | Bank list | Yes |
| POST | `/v1/payouts/resolve` | Account name for a bank and number; `null` when the lookup is down and the user must type it | Yes |
| PUT | `/v1/payouts` | Submit bank details for approval (409 if the name differs from the one confirmed) | Yes |
| DELETE | `/v1/payouts` | Disconnect; links stop taking payments | Yes |
| GET | `/v1/admin/payouts` | Requests with full bank details | Admin |
| POST | `/v1/admin/payouts/{user_id}/approve`, `/needs-fixing`, `/off` | Attach a subaccount code, send back with a reason, switch off | Admin |
| GET, POST | `/v1/payouts/notices`, `/v1/payouts/notices/seen` | "Payment received" notices | Yes |
| GET | `/v1/pay/{token}` | Public invoice summary | No |
| POST | `/v1/pay/{token}/opened` | Log that the link was opened | No |
| POST | `/v1/pay/{token}/checkout` | Start Paystack checkout for the balance due | No |
| GET | `/v1/pay/{token}/status?reference=` | Confirm with Paystack after the return | No |

Payments arrive on the same webhook URL as Pro, so there is nothing to add in Paystack.

Before turning it on:

1. Make sure an admin (`is_admin`) can open `/admin/payouts` and that SMTP works: that's how requests
   reach you (`PAYOUT_ALERT_EMAIL`, default support@devchi.me).
2. "Pass transaction fees to customers" must be off: it changes the amount charged, and such a
   payment is held as `mismatch` instead of marking the invoice paid.
3. Set `PAYMENT_LINKS_ENABLED=true` (and `PAYMENT_LINK_FEE_PERCENT`, `PAYMENT_LINK_FEE_CAP_KOBO` to
   change the Free plan fee; Pro pays none).

**Approving one vendor**

1. Open Admin > Payouts on the web (the email to `PAYOUT_ALERT_EMAIL` links there).
2. In the Paystack dashboard, in the mode the page names, create a **new** subaccount with the bank and
   account number shown. Never edit an old one for a bank change: that moves the vendor's money before
   the change is approved. The percentage doesn't matter; every payment sends its own fee.
3. Copy its `ACCT_...` code, choose **Attach code**, paste it, then **Check and activate**. A different
   bank, number or mode is refused. If Paystack can't be asked, compare the details yourself and tick the box.
4. Or choose **Needs fixing** and give a reason the vendor sees in Settings (it isn't emailed).

Paystack answers `POST /subaccount` with 403 "Sorry, We cannot add subaccount at the moment" for this
account. Once Paystack allows it, `PAYOUT_AUTO_CREATE=true` creates and activates subaccounts without
an admin; anything that fails still waits in Admin > Payouts.

The webhook ignores references and subscriptions that aren't InvoyQ's, because other Devchi services
share the Paystack account. Paystack has one webhook URL per mode for the whole account.

With a test key the bank list includes Paystack's "Test Bank" (`001`), because test mode allows only
three real account lookups a day. `scripts/apply_failed_paystack_event.py` also settles failed
invoice payments.

### Reminders

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/v1/send-reminder` | Not available yet: always 501, nothing is sent | Yes |

## 🗃️ Database Models

All models use MongoDB with string-based ObjectId primary keys.

### User
- `id` (string ObjectId), `email`, `hashed_password`, `full_name`, `is_active`, `is_verified`
- `verification_token`, `verification_token_expiry`
- Pro subscription fields: `is_pro`, `subscription_status`, `subscription_id`, etc.
- OAuth fields: `google_id`, `profile_picture`
- Business info: `company_name`, `company_logo_url`

### Client
- `id` (string ObjectId), `user_id` (string), `name`, `email`, `phone`, `address`
- Timestamps: `created_at`, `updated_at`

### Invoice
- `id` (string ObjectId), `user_id` (string), `client_id` (string)
- `number`, `status`, `due_date`, `issue_date`
- `items` (list), `subtotal`, `tax`, `total`, `pdf_url`, `payment_link`
- Timestamps: `created_at`, `updated_at`

### Product
- `id` (string ObjectId), `user_id` (string)
- `name`, `sku` (unique per user), `description`, `price`, `currency`
- `quantity`, `is_active`, `category`, `tags` (list)
- Timestamps: `created_at`, `updated_at`

### Expense
- `id` (string ObjectId), `user_id` (string)
- `category`, `description`, `amount`, `currency`, `vendor`
- `date`, `tags` (list), `notes`
- Timestamps: `created_at`, `updated_at`

### Extraction
- `id` (string ObjectId), `user_id` (string)
- `source_type`, `raw_text`, `parsed_data`, `confidence`
- Timestamps: `created_at`

### Payment
- `id` (string ObjectId), `invoice_id` (string)
- `amount`, `provider`, `provider_ref`, `status`
- Timestamps: `created_at`, `updated_at`

**⚠️ Breaking Change from v1:** All ID fields are now strings (MongoDB ObjectIds) instead of integers.

## 🧪 Testing

The test suite uses MongoDB with automatic database cleanup.

### Run Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app

# Run specific test file
pytest tests/test_products.py

# Run specific test class
pytest tests/test_expenses.py::TestExpensesAPI

# Run tests with markers
pytest -m integration  # Run only integration tests
pytest -m unit         # Run only unit tests

# Verbose output
pytest -v
```

### Test Configuration

Tests use a separate MongoDB database (`test_invoiq_db`) that is automatically:
- Created before each test function
- Populated with necessary indexes
- Cleaned up after each test

Test fixtures provide:
- Authenticated test users (regular and pro)
- Pre-created entities (clients, products, expenses)
- Factory functions for bulk data creation

**Note**: Ensure MongoDB is running before running tests.

## 🚀 Deployment

### Using Docker
```bash
# Build image
docker build -t invoyq-backend .

# Run container
docker run -p 8000:8000 --env-file .env invoyq-backend
```

### Using Docker Compose
```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f backend
```

### Production Considerations

1. **Database**: Use MongoDB Atlas for production with proper authentication
   - Enable authentication on your MongoDB instance
   - Use connection string with authentication: `mongodb://username:password@host:port/db`
   - Enable SSL/TLS for encrypted connections
   - Set up replica sets for high availability

2. **Secret Key**: Generate a secure random secret key (min 32 characters)
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

3. **CORS**: Configure `allow_origins` restrictively in [main.py](app/main.py#L18-L25)

4. **SSL**: Enable HTTPS and secure cookie settings

5. **Rate Limiting**: Configure rate limiting for API endpoints (already implemented)

6. **Monitoring**: Add logging and health check endpoints

7. **MongoDB Indexes**: Indexes are created automatically on startup (see logs)

8. **Environment Variables**: Never commit `.env` file, use secure secrets management

9. **Email**: Configure SMTP settings for email verification (Gmail, SendGrid, etc.)

## ✉️ Growth emails

Welcome email on verification, then two first-invoice nudges (24 h and 72 h after verification) for users with no invoices, by email and (if the app registered a push token) push. Rules: Africa/Lagos send window `GROWTH_SEND_WINDOW` (default `09-19`), at most one message per user per Lagos day, nothing after day 7 or once the user has any invoice (soft-deleted ones count). Every message is claimed in the `message_log` collection (unique on user + message) before sending, so overlapping runs never double-send, and nothing is retried.

Settings: `GROWTH_EMAILS_ENABLED` (master switch, default off; also gates the inline welcome), `PUSH_ENABLED` (push needs both), `EXPO_ACCESS_TOKEN` (optional), `GROWTH_SHIP_DATE` (`YYYY-MM-DD`; users verified earlier are left alone; unset = nobody gets anything), `APP_BASE_URL` (unsubscribe links) and `FRONTEND_URL` (buttons, `/go/new-invoice`).

The job runs from cron every 15 minutes. The venv path matches the deploy workflow's shared venv at `../../backend/venv`; create the log folder first with `mkdir -p logs` in the backend directory:

```cron
*/15 * * * * cd /var/www/…/backend && ../../backend/venv/bin/python -m app.jobs.nudges >> logs/nudges.log 2>&1
```

Each run prints one line with counts by final status, e.g. `welcome sent=2 skipped=1; nudge1 sent=3`.

```bash
python -m app.jobs.nudges --dry-run            # what is due now; claims and sends nothing
python -m app.jobs.nudges --backfill-nudge2    # once, on ship day: Nudge 2 to users verified in the last 14 days with no invoices
```

Run the backfill **once, on ship day, between 09:00 and 19:00 Lagos time, with the cron entry paused** (comment it out, run `--backfill-nudge2 --dry-run`, then `--backfill-nudge2`, then re-enable cron). It doesn't apply the send window itself, and it skips anyone who already has a growth message.

Emails carry `List-Unsubscribe` / `List-Unsubscribe-Post` (RFC 8058 one-click: mail clients `POST /v1/growth/unsubscribe?token=…`, which opts out directly). The footer link (`GET`) does not opt out, so link scanners can't unsubscribe anyone: it redirects to the web page `/unsubscribe?token=…`, whose confirm button POSTs and then shows `/unsubscribed`. Users can also switch `growth_email_opt_out` / `push_opt_out` via `PATCH /v1/me`. Verification, password-reset and reminder emails ignore the opt-out.

## 📝 API Response Examples

### Authentication
```json
// POST /v1/auth/register
{
  "email": "user@example.com",
  "password": "securepassword",
  "full_name": "John Doe"
}

// Response
{
  "id": 1,
  "email": "user@example.com",
  "full_name": "John Doe",
  "is_active": true,
  "is_pro": false
}
```

### Invoice Creation
```json
// POST /v1/invoices
{
  "client_id": 1,
  "number": "INV-001",
  "due_date": "2024-01-15",
  "items": [
    {
      "description": "Web Development",
      "quantity": 1,
      "unit_price": 1500.00
    }
  ],
  "notes": "Payment due within 30 days"
}
```

### Extraction
```json
// POST /v1/extract-job-details
{
  "text": "I need a website built by January 15th. Budget is $1500."
}

// Response
{
  "extraction_id": 123,
  "parsed_data": {
    "jobs": ["Website development"],
    "deadline": "2024-01-15",
    "amount": 1500.00,
    "currency": "USD"
  },
  "confidence": 0.85
}
```

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the LICENSE file for details.

## 🔗 Related

- [Frontend Repository](../frontend) - Next.js frontend application
- [Documentation](../docs) - Detailed API documentation
- [Deployment Guide](../docs/deployment.md) - Production deployment guide
