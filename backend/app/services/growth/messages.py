"""Copy for the welcome email and the first-invoice nudges (email + push).

The wording is the approved copy from the growth plan; change it there first.
"""

from dataclasses import dataclass
from html import escape

from app.core.config import settings
from app.services.growth.schedule import MessageKey


@dataclass(frozen=True)
class EmailContent:
    subject: str
    html: str
    text: str


@dataclass(frozen=True)
class PushContent:
    title: str
    body: str
    data: dict


@dataclass(frozen=True)
class _Copy:
    subject: str
    paragraphs: tuple[str, ...]  # text before the steps
    steps: tuple[str, ...]  # numbered list, may be empty
    button: str
    image_alt: str | None = None  # Nudge 1 carries a screenshot after the steps


_NUDGE2 = _Copy(
    subject="Prefer to type it in yourself?",
    paragraphs=("The AI is optional. If you'd rather fill in an invoice yourself, it's four steps:",),
    steps=(
        "Go to Invoices and tap New.",
        "Pick a client or add a new one.",
        "Add each item with its quantity and price. InvoyQ works out the totals.",
        "Save, then download or share the PDF.",
    ),
    button="Create an invoice",
)

_COPY: dict[MessageKey, _Copy] = {
    "welcome": _Copy(
        subject="Your InvoyQ account is ready",
        paragraphs=(
            "Your email is confirmed, so you're all set.",
            "InvoyQ turns the orders you already get on WhatsApp, Instagram or SMS into proper invoices, "
            "and keeps track of who has paid.",
            "One thing to try now: copy a WhatsApp order, paste it into InvoyQ, and get an invoice back.",
        ),
        steps=(),
        button="Create your first invoice",
    ),
    "nudge1": _Copy(
        subject="Your first invoice takes about a minute",
        paragraphs=("Here's the quickest way to send your first invoice:",),
        steps=(
            "Copy an order from WhatsApp, the customer's message or your own reply.",
            "In InvoyQ, go to Invoices, tap New, then Extract with AI, and paste it.",
            "Check the client, items and total, then save and share the PDF.",
        ),
        button="Create an invoice",
        image_alt="The Extract with AI sheet with a pasted order and the filled-in invoice",
    ),
    "nudge2": _NUDGE2,
    "nudge2_backfill": _NUDGE2,
}

_PUSH: dict[MessageKey, tuple[str, str]] = {
    "nudge1": ("Got a WhatsApp order?", "Paste it into InvoyQ and get an invoice in about a minute."),
    "nudge2": ("Prefer typing it in?", "You can create an invoice by hand in four steps."),
    "nudge2_backfill": ("Prefer typing it in?", "You can create an invoice by hand in four steps."),
}

FOOTER = "You're getting this because you signed up for InvoyQ."
FOOTER_LINK = "Stop these emails"
SIGN_OFF = "The InvoyQ team"


def _frontend() -> str:
    return settings.FRONTEND_URL.rstrip("/")


def new_invoice_link() -> str:
    """Web page that opens the app's create-invoice screen on phones, the dashboard elsewhere."""
    return f"{_frontend()}/go/new-invoice"


def app_create_invoice_link() -> str:
    return f"{settings.MOBILE_APP_SCHEME}://invoices/create"


def first_name(full_name: str | None) -> str:
    parts = (full_name or "").split()
    return parts[0] if parts else "there"


def render_email(message: MessageKey, name: str, unsubscribe_url: str) -> EmailContent:
    copy = _COPY[message]
    link = new_invoice_link()
    image_url = settings.GROWTH_NUDGE1_IMAGE_URL

    # Plain text
    text = [f"Hi {name},", ""]
    for p in copy.paragraphs:
        text += [p, ""]
    if copy.steps:
        text += [f"{i}. {s}" for i, s in enumerate(copy.steps, 1)] + [""]
    text += [f"{copy.button}: {link}", "", SIGN_OFF, "", "--", f"{FOOTER} {FOOTER_LINK}: {unsubscribe_url}"]

    # HTML (inline styles: most mail clients ignore <style>)
    p_style = "margin:0 0 16px;font-size:16px;line-height:1.6;color:#1f2937;"
    html = [f'<p style="{p_style}">Hi {escape(name)},</p>']
    html += [f'<p style="{p_style}">{escape(p)}</p>' for p in copy.paragraphs]
    if copy.steps:
        items = "".join(f'<li style="margin:0 0 8px;">{escape(s)}</li>' for s in copy.steps)
        html.append(f'<ol style="{p_style}padding-left:22px;">{items}</ol>')
    if copy.image_alt and image_url:
        html.append(
            f'<p style="margin:0 0 16px;"><img src="{escape(image_url)}" alt="{escape(copy.image_alt)}" '
            'width="520" style="display:block;max-width:100%;height:auto;border:1px solid #e5e7eb;'
            'border-radius:8px;"></p>'
        )
    html.append(
        f'<p style="margin:24px 0;"><a href="{escape(link)}" style="display:inline-block;padding:12px 24px;'
        'background-color:#4F46E5;color:#ffffff;text-decoration:none;border-radius:6px;font-size:16px;'
        f'font-weight:600;">{escape(copy.button)}</a></p>'
    )
    html.append(f'<p style="{p_style}">{SIGN_OFF}</p>')

    body = "\n".join(html)
    page = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;padding:0;background-color:#f9fafb;font-family:Arial,Helvetica,sans-serif;">
<div style="max-width:600px;margin:0 auto;padding:24px 16px;">
<div style="background-color:#ffffff;border-radius:8px;padding:32px 28px;">
{body}
</div>
<p style="margin:16px 0 0;font-size:12px;line-height:1.5;color:#6b7280;text-align:center;">{escape(FOOTER)}
<a href="{escape(unsubscribe_url)}" style="color:#6b7280;text-decoration:underline;">{FOOTER_LINK}</a></p>
</div>
</body>
</html>
"""
    return EmailContent(subject=copy.subject, html=page, text="\n".join(text) + "\n")


def push_content(message: MessageKey) -> PushContent | None:
    """Push copy for a message, or None for email-only messages (the welcome)."""
    if message not in _PUSH:
        return None
    title, body = _PUSH[message]
    return PushContent(title=title, body=body, data={"url": app_create_invoice_link()})
