"""
MongoDB index specifications for InvoIQ collections.
Defines all indexes needed for optimal query performance.
"""

# Index specifications by collection
# Format: {collection_name: [index_spec, ...]}

MONGO_INDEXES = {
    "users": [
        {
            "keys": [("email", 1)],
            "unique": True,
            "name": "idx_users_email_unique"
        },
        {
            "keys": [("is_active", 1)],
            "name": "idx_users_is_active"
        },
        {
            "keys": [("oauth_provider", 1), ("oauth_provider_id", 1)],
            "sparse": True,  # Only index documents with these fields
            "name": "idx_users_oauth"
        },
        {
            "keys": [("subscription_status", 1), ("is_pro", 1)],
            "name": "idx_users_subscription"
        },
        {
            "keys": [("created_at", -1)],
            "name": "idx_users_created"  # admin stats date ranges
        },
        {
            "keys": [("verified_at", -1)],
            "name": "idx_users_verified_at"  # growth job: recently verified users
        },
        {
            "keys": [("paystack_subscription_code", 1)],
            "sparse": True,
            "name": "idx_users_paystack_subscription"  # webhook user lookup
        },
        {
            "keys": [("paystack_customer_code", 1)],
            "sparse": True,
            "name": "idx_users_paystack_customer"  # webhook user lookup
        }
    ],
    
    "clients": [
        {
            "keys": [("user_id", 1)],
            "name": "idx_clients_user_id"
        },
        {
            "keys": [("user_id", 1), ("name", 1)],
            "name": "idx_clients_user_name"
        },
        {
            "keys": [("email", 1)],
            "sparse": True,
            "name": "idx_clients_email"
        },
        {
            "keys": [("name", "text")],  # Text index for search
            "name": "idx_clients_name_text"
        }
    ],
    
    "products": [
        {
            "keys": [("user_id", 1), ("sku", 1)],
            "unique": True,
            "name": "idx_products_user_sku_unique"
        },
        {
            "keys": [("user_id", 1), ("is_active", 1)],
            "name": "idx_products_user_active"
        },
        {
            "keys": [("user_id", 1), ("created_at", -1)],
            "name": "idx_products_user_created"
        },
        {
            "keys": [("name", "text"), ("description", "text")],
            "name": "idx_products_text_search",
            "weights": {"name": 10, "description": 1}  # Name more important in search
        }
    ],
    
    "invoices": [
        {
            "keys": [("user_id", 1), ("number", 1)],
            "unique": True,
            "sparse": True,  # Allow null numbers (auto-generated)
            "name": "idx_invoices_user_number_unique"
        },
        {
            "keys": [("user_id", 1), ("status", 1)],
            "name": "idx_invoices_user_status"
        },
        {
            "keys": [("user_id", 1), ("client_id", 1)],
            "name": "idx_invoices_user_client"
        },
        {
            "keys": [("user_id", 1), ("issued_date", -1)],
            "name": "idx_invoices_user_issued_date"
        },
        {
            "keys": [("user_id", 1), ("due_date", 1)],
            "name": "idx_invoices_user_due_date"
        },
        {
            "keys": [("user_id", 1), ("status", 1), ("due_date", 1)],
            "name": "idx_invoices_user_status_due"
        },
        {
            "keys": [("user_id", 1), ("created_at", -1)],
            "name": "idx_invoices_user_created"
        },
        {
            "keys": [("number", "text")],
            "name": "idx_invoices_number_text"
        },
        {
            "keys": [("pay_token", 1)],
            "unique": True,
            "partialFilterExpression": {"pay_token": {"$type": "string"}},
            "name": "idx_invoices_pay_token_unique"  # public pay page lookup
        }
    ],
    
    "expenses": [
        {
            "keys": [("user_id", 1), ("date", -1)],
            "name": "idx_expenses_user_date"
        },
        {
            "keys": [("user_id", 1), ("category", 1)],
            "name": "idx_expenses_user_category"
        },
        {
            "keys": [("user_id", 1), ("category", 1), ("date", -1)],
            "name": "idx_expenses_user_category_date"
        },
        {
            "keys": [("user_id", 1), ("created_at", -1)],
            "name": "idx_expenses_user_created"
        },
        {
            "keys": [("tags", 1)],
            "sparse": True,
            "name": "idx_expenses_tags"
        }
    ],
    
    # Monthly plan usage: one document per (user, "YYYY-MM") with invoice / extraction counters
    "usage": [
        {
            "keys": [("user_id", 1), ("period", 1)],
            "unique": True,
            "name": "idx_usage_user_period_unique"
        }
    ],

    # Growth messages: one row per (user, message). The unique index is what stops two
    # overlapping job runs from sending the same message twice.
    "message_log": [
        {
            "keys": [("user_id", 1), ("message", 1)],
            "unique": True,
            "name": "idx_message_log_user_message_unique"
        }
    ],

    # Paystack webhook deliveries already handled. Paystack events have no top-level id, so
    # key = event + ":" + (data.id or data.subscription_code or data.invoice_code). The unique
    # index makes a retried delivery a no-op.
    "paystack_events": [
        {
            "keys": [("key", 1)],
            "unique": True,
            "name": "idx_paystack_events_key_unique"
        }
    ],

    # Paystack webhook events whose background processing failed (Paystack will not retry
    # after our 200). Replayed by key with scripts/replay_paystack_event.py --failed-key.
    "paystack_events_failed": [
        {
            "keys": [("key", 1)],
            "name": "idx_paystack_events_failed_key"
        }
    ],

    # Paystack checkouts started by /v1/payments/subscribe. verify looks the reference up and
    # requires it to belong to the caller.
    "payment_attempts": [
        {
            "keys": [("reference", 1)],
            "unique": True,
            "name": "idx_payment_attempts_reference_unique"
        },
        {
            "keys": [("user_id", 1), ("created_at", -1)],
            "name": "idx_payment_attempts_user_created"
        }
    ],

    # The vendor's bank for payment links: one Paystack subaccount per user
    "payout_accounts": [
        {
            "keys": [("user_id", 1)],
            "unique": True,
            "name": "idx_payout_accounts_user_unique"
        },
        {
            # Every subaccount code a user has had: one code never belongs to two users
            "keys": [("codes", 1)],
            "unique": True,
            "partialFilterExpression": {"codes": {"$exists": True}},
            "name": "idx_payout_accounts_codes_unique"
        }
    ],

    # Checkouts opened from a pay link. The reference ties a Paystack charge to one invoice.
    "invoice_payments": [
        {
            "keys": [("reference", 1)],
            "unique": True,
            "name": "idx_invoice_payments_reference_unique"
        },
        {
            "keys": [("invoice_id", 1), ("created_at", -1)],
            "name": "idx_invoice_payments_invoice_created"
        },
        {
            "keys": [("user_id", 1), ("status", 1), ("paid_at", -1)],
            "name": "idx_invoice_payments_user_status_paid"  # "Payment received" notices
        }
    ],

    # Product events counted by /v1/stats/overview (ids and time only)
    "product_events": [
        {
            "keys": [("name", 1), ("created_at", -1)],
            "name": "idx_product_events_name_created"
        }
    ],

    # Expo push tokens, one per device
    "push_tokens": [
        {
            "keys": [("token", 1)],
            "unique": True,
            "name": "idx_push_tokens_token_unique"
        },
        {
            "keys": [("user_id", 1)],
            "name": "idx_push_tokens_user"
        }
    ],

    "extractions": [
        {
            "keys": [("user_id", 1), ("created_at", -1)],
            "sparse": True,  # user_id is nullable for anonymous extractions
            "name": "idx_extractions_user_created"
        },
        {
            "keys": [("source_type", 1)],
            "name": "idx_extractions_source_type"
        },
        {
            "keys": [("created_at", -1)],
            "name": "idx_extractions_created"
        }
    ]
}


# Compound index patterns for common queries
QUERY_PATTERNS = {
    "users": {
        "find_by_email": "idx_users_email_unique",
        "list_active": "idx_users_is_active",
        "list_pro_users": "idx_users_subscription"
    },
    
    "clients": {
        "list_by_user": "idx_clients_user_id",
        "search_by_name": "idx_clients_name_text",
        "list_by_user_sorted": "idx_clients_user_name"
    },
    
    "products": {
        "find_by_sku": "idx_products_user_sku_unique",
        "list_active_products": "idx_products_user_active",
        "search_products": "idx_products_text_search",
        "list_recent": "idx_products_user_created"
    },
    
    "invoices": {
        "find_by_number": "idx_invoices_user_number_unique",
        "list_by_status": "idx_invoices_user_status",
        "list_by_client": "idx_invoices_user_client",
        "list_by_due_date": "idx_invoices_user_due_date",
        "list_overdue": "idx_invoices_user_status_due",
        "list_recent": "idx_invoices_user_created",
        "weekly_monthly_filter": "idx_invoices_user_issued_date"
    },
    
    "expenses": {
        "list_by_date": "idx_expenses_user_date",
        "list_by_category": "idx_expenses_user_category",
        "weekly_monthly_by_category": "idx_expenses_user_category_date",
        "list_by_tags": "idx_expenses_tags"
    }
}


# Index creation commands (for reference/documentation)
INDEX_CREATION_COMMANDS = """
# MongoDB shell commands to create indexes manually (for reference)

# Users
db.users.createIndex({email: 1}, {unique: true, name: "idx_users_email_unique"})
db.users.createIndex({is_active: 1}, {name: "idx_users_is_active"})
db.users.createIndex({oauth_provider: 1, oauth_provider_id: 1}, {sparse: true, name: "idx_users_oauth"})
db.users.createIndex({subscription_status: 1, is_pro: 1}, {name: "idx_users_subscription"})

# Clients
db.clients.createIndex({user_id: 1}, {name: "idx_clients_user_id"})
db.clients.createIndex({user_id: 1, name: 1}, {name: "idx_clients_user_name"})
db.clients.createIndex({email: 1}, {sparse: true, name: "idx_clients_email"})
db.clients.createIndex({name: "text"}, {name: "idx_clients_name_text"})

# Products
db.products.createIndex({user_id: 1, sku: 1}, {unique: true, name: "idx_products_user_sku_unique"})
db.products.createIndex({user_id: 1, is_active: 1}, {name: "idx_products_user_active"})
db.products.createIndex({user_id: 1, created_at: -1}, {name: "idx_products_user_created"})
db.products.createIndex({name: "text", description: "text"}, {name: "idx_products_text_search", weights: {name: 10, description: 1}})

# Invoices
db.invoices.createIndex({user_id: 1, number: 1}, {unique: true, sparse: true, name: "idx_invoices_user_number_unique"})
db.invoices.createIndex({user_id: 1, status: 1}, {name: "idx_invoices_user_status"})
db.invoices.createIndex({user_id: 1, client_id: 1}, {name: "idx_invoices_user_client"})
db.invoices.createIndex({user_id: 1, issued_date: -1}, {name: "idx_invoices_user_issued_date"})
db.invoices.createIndex({user_id: 1, due_date: 1}, {name: "idx_invoices_user_due_date"})
db.invoices.createIndex({user_id: 1, status: 1, due_date: 1}, {name: "idx_invoices_user_status_due"})
db.invoices.createIndex({user_id: 1, created_at: -1}, {name: "idx_invoices_user_created"})
db.invoices.createIndex({number: "text"}, {name: "idx_invoices_number_text"})

# Expenses
db.expenses.createIndex({user_id: 1, date: -1}, {name: "idx_expenses_user_date"})
db.expenses.createIndex({user_id: 1, category: 1}, {name: "idx_expenses_user_category"})
db.expenses.createIndex({user_id: 1, category: 1, date: -1}, {name: "idx_expenses_user_category_date"})
db.expenses.createIndex({user_id: 1, created_at: -1}, {name: "idx_expenses_user_created"})
db.expenses.createIndex({tags: 1}, {sparse: true, name: "idx_expenses_tags"})

# Extractions
db.extractions.createIndex({user_id: 1, created_at: -1}, {sparse: true, name: "idx_extractions_user_created"})
db.extractions.createIndex({source_type: 1}, {name: "idx_extractions_source_type"})
db.extractions.createIndex({created_at: -1}, {name: "idx_extractions_created"})
"""
