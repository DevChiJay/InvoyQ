from datetime import date

import pytest

from app.core.config import parse_ship_date


def test_ship_date_from_env_text_is_a_date():
    assert parse_ship_date("2026-12-01") == date(2026, 12, 1)


def test_ship_date_unset_or_blank_is_none():
    assert parse_ship_date(None) is None
    assert parse_ship_date("  ") is None


def test_ship_date_bad_value_fails_at_startup():
    with pytest.raises(ValueError):
        parse_ship_date("01/12/2026")
