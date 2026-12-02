import logging

import pytest

from app.core.key_guard import check_paystack_keys


def test_live_secret_refused_off_production_without_leaking_key():
    with pytest.raises(RuntimeError) as err:
        check_paystack_keys("development", "sk_live_x", None)
    assert "sk_live_x" not in str(err.value)


def test_mixed_test_and_live_keys_refused():
    with pytest.raises(RuntimeError) as err:
        check_paystack_keys("production", "sk_live_x", "pk_test_y")
    assert "sk_live_x" not in str(err.value)
    assert "pk_test_y" not in str(err.value)


def test_matching_test_keys_pass():
    check_paystack_keys("development", "sk_test_x", "pk_test_y")


def test_live_keys_pass_in_production():
    check_paystack_keys("production", "sk_live_x", "pk_live_y")


def test_no_keys_passes_because_payments_are_simply_off():
    check_paystack_keys("development", None, None)
    check_paystack_keys("production", None, None)


def test_test_secret_on_production_passes_with_a_warning(caplog):
    with caplog.at_level(logging.WARNING):
        check_paystack_keys("production", "sk_test_x", None)
    assert any("test" in r.message.lower() for r in caplog.records)
    assert "sk_test_x" not in caplog.text


@pytest.mark.parametrize("secret", ["abc123", "pk_test_x", "sk_x"])
def test_secret_with_unknown_prefix_refused(secret):
    with pytest.raises(RuntimeError) as err:
        check_paystack_keys("development", secret, None)
    assert secret not in str(err.value)


def test_payments_enabled_only_with_secret_key_and_plan_code():
    from app.core.config import Settings

    assert not Settings(PAYMENTS_ENABLED=True, PAYSTACK_SECRET_KEY=None, PAYSTACK_PLAN_CODE_NGN=None).PAYMENTS_ENABLED
    assert not Settings(PAYMENTS_ENABLED=True, PAYSTACK_SECRET_KEY="sk_test_x", PAYSTACK_PLAN_CODE_NGN=None).PAYMENTS_ENABLED
    assert not Settings(PAYMENTS_ENABLED=True, PAYSTACK_SECRET_KEY=None, PAYSTACK_PLAN_CODE_NGN="PLN_x").PAYMENTS_ENABLED
    assert Settings(PAYMENTS_ENABLED=True, PAYSTACK_SECRET_KEY="sk_test_x", PAYSTACK_PLAN_CODE_NGN="PLN_x").PAYMENTS_ENABLED
    # An explicit false still switches payments off
    assert not Settings(PAYMENTS_ENABLED=False, PAYSTACK_SECRET_KEY="sk_test_x", PAYSTACK_PLAN_CODE_NGN="PLN_x").PAYMENTS_ENABLED


async def test_startup_refuses_live_key_before_connecting_to_mongo(monkeypatch):
    from app.core.config import settings
    from app.main import app, lifespan

    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", "sk_live_x")
    with pytest.raises(RuntimeError) as err:
        async with lifespan(app):
            pass
    assert "sk_live_x" not in str(err.value)
