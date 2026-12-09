from datetime import date, datetime, timedelta

import pytest

from app.services.growth.schedule import UserFacts, due_message, parse_window

SHIP = date(2026, 12, 1)
# 10:00 Lagos == 09:00 UTC
VERIFIED = datetime(2026, 12, 2, 9, 0)


def facts(**kw) -> UserFacts:
    base = dict(
        verified_at=VERIFIED,
        is_verified=True,
        invoice_count=0,
        email_opt_out=False,
        sent={"welcome": VERIFIED},
    )
    base.update(kw)
    return UserFacts(**base)


def test_parse_window():
    assert parse_window("09-19") == (9, 19)
    assert parse_window("8-20") == (8, 20)


def test_nudge1_due_at_24h_with_no_invoices():
    now = VERIFIED + timedelta(hours=24)  # 10:00 Lagos next day
    assert due_message(facts(), now, SHIP) == "nudge1"


def test_nothing_before_24h():
    now = VERIFIED + timedelta(hours=23, minutes=59)
    assert due_message(facts(), now, SHIP) is None


def test_nudge2_due_at_72h_after_nudge1():
    sent = {"welcome": VERIFIED, "nudge1": VERIFIED + timedelta(hours=24)}
    now = VERIFIED + timedelta(hours=72)
    assert due_message(facts(sent=sent), now, SHIP) == "nudge2"


def test_nudge2_skipped_if_any_invoice():
    sent = {"welcome": VERIFIED, "nudge1": VERIFIED + timedelta(hours=24)}
    now = VERIFIED + timedelta(hours=72)
    assert due_message(facts(sent=sent, invoice_count=1), now, SHIP) is None


def test_nothing_before_72h_after_nudge1():
    sent = {"welcome": VERIFIED, "nudge1": VERIFIED + timedelta(hours=24)}
    now = VERIFIED + timedelta(hours=71)
    assert due_message(facts(sent=sent), now, SHIP) is None


def test_nudge2_backfill_blocks_nudge2():
    sent = {
        "welcome": VERIFIED,
        "nudge1": VERIFIED + timedelta(hours=24),
        "nudge2_backfill": VERIFIED + timedelta(hours=48),
    }
    now = VERIFIED + timedelta(hours=72)
    assert due_message(facts(sent=sent), now, SHIP) is None


def test_stops_after_day_7():
    now = VERIFIED + timedelta(days=7, minutes=1)
    assert due_message(facts(sent={"welcome": VERIFIED}), now, SHIP) is None


def test_not_verified_gets_nothing():
    now = VERIFIED + timedelta(hours=24)
    assert due_message(facts(is_verified=False), now, SHIP) is None
    assert due_message(facts(verified_at=None), now, SHIP) is None


def test_welcome_caught_if_never_sent():
    now = VERIFIED + timedelta(hours=1)  # 11:00 Lagos, inside window
    assert due_message(facts(sent={}), now, SHIP) == "welcome"


def test_one_message_per_lagos_day():
    # welcome sent 23:30 UTC on Dec 2 == 00:30 Lagos Dec 3
    sent = {"welcome": datetime(2026, 12, 2, 23, 30)}
    now = datetime(2026, 12, 3, 9, 0)  # 10:00 Lagos Dec 3, nudge1 otherwise due
    f = facts(verified_at=datetime(2026, 12, 2, 8, 0), sent=sent)
    assert due_message(f, now, SHIP) is None
    # next Lagos day it is allowed again
    assert due_message(f, datetime(2026, 12, 4, 9, 0), SHIP) == "nudge1"


def test_due_message_waits_for_send_window():
    # verified 22:50 Lagos (21:50 UTC); nudge1 due 22:50 Lagos next day
    verified = datetime(2026, 12, 2, 21, 50)
    f = facts(verified_at=verified, sent={"welcome": verified})
    due_at = verified + timedelta(hours=24)
    assert due_message(f, due_at, SHIP) is None
    # 09:00 Lagos == 08:00 UTC the day after
    assert due_message(f, datetime(2026, 12, 4, 8, 0), SHIP) == "nudge1"
    # 08:59 Lagos still outside, 19:00 Lagos is outside (end exclusive)
    assert due_message(f, datetime(2026, 12, 4, 7, 59), SHIP) is None
    assert due_message(f, datetime(2026, 12, 4, 18, 0), SHIP) is None
    assert due_message(f, datetime(2026, 12, 4, 17, 59), SHIP) == "nudge1"


def test_window_wait_still_stops_after_day_7():
    verified = datetime(2026, 12, 2, 21, 50)
    f = facts(verified_at=verified, sent={"welcome": verified})
    # day 7 passes during the night; next window opens after the deadline
    assert due_message(f, datetime(2026, 12, 10, 8, 0), SHIP) is None


def test_users_verified_before_ship_date_get_nothing_from_schedule():
    verified = datetime(2026, 11, 30, 9, 0)
    f = facts(verified_at=verified, sent={})
    assert due_message(f, verified + timedelta(hours=30), SHIP) is None


def test_ship_date_compared_by_lagos_calendar_date():
    # 23:30 UTC Nov 30 == 00:30 Lagos Dec 1 -> on ship date, eligible
    verified = datetime(2026, 11, 30, 23, 30)
    f = facts(verified_at=verified, sent={"welcome": verified})
    assert due_message(f, datetime(2026, 12, 2, 9, 0), SHIP) == "nudge1"


def test_unset_ship_date_fails_closed():
    now = VERIFIED + timedelta(hours=24)
    assert due_message(facts(), now, None) is None
    assert due_message(facts(sent={}), VERIFIED + timedelta(hours=1), None) is None


def test_never_resends_a_sent_message():
    sent = {
        "welcome": VERIFIED,
        "nudge1": VERIFIED + timedelta(hours=24),
        "nudge2": VERIFIED + timedelta(hours=72),
    }
    for hours in (25, 49, 73, 100, 150):
        assert due_message(facts(sent=sent), VERIFIED + timedelta(hours=hours), SHIP) is None
    # nudge1 sent, 25h in: do not send nudge1 again
    sent1 = {"welcome": VERIFIED, "nudge1": VERIFIED + timedelta(hours=24)}
    assert due_message(facts(sent=sent1), VERIFIED + timedelta(hours=48), SHIP) is None


def test_opt_out_does_not_change_decision():
    now = VERIFIED + timedelta(hours=24)
    assert due_message(facts(email_opt_out=True), now, SHIP) == "nudge1"
