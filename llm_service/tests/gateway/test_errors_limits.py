"""Error envelope and built-in ceilings (spec 022 FR-018, FR-050, FR-051)."""

import pytest

from src.gateway import limits
from src.gateway.errors import STATUS, GatewayError


def test_error_body_has_the_agreed_shape():
    err = GatewayError.of("over_ceiling", "too high", field="max_tokens", limit=10)
    assert err.status == 422
    assert err.body() == {
        "error": {
            "code": "over_ceiling",
            "message": "too high",
            "field": "max_tokens",
            "limit": 10,
        },
        "foundry": {"provider_attempt": "not_sent", "provider_status": None},
    }


def test_field_and_limit_are_left_out_when_absent():
    body = GatewayError.of("unauthorized", "no").body()
    assert body["error"] == {"code": "unauthorized", "message": "no"}


@pytest.mark.parametrize(
    "code,status",
    [
        ("unauthorized", 401),
        ("connection_not_approved", 403),
        ("admin_unauthorized", 403),
        ("pin_invalid", 409),
        ("pin_expired", 409),
        ("pin_connection_changed", 409),
        ("request_too_large", 413),
        ("invalid_request", 422),
        ("unsupported_setting", 422),
        ("unsupported_content", 422),
        ("unsupported_provider", 422),
        ("over_ceiling", 422),
        ("price_not_declared", 422),
        ("price_currency_mismatch", 422),
        ("price_expires_too_soon", 422),
        ("provider_error", 502),
        ("context_exceeded", 502),
        ("provider_unreachable", 502),
        ("gateway_unavailable", 503),
        ("provider_timeout", 504),
    ],
)
def test_every_code_has_its_status(code, status):
    assert STATUS[code] == status
    assert GatewayError.of(code, "m").status == status


def test_an_unknown_code_is_a_programming_error():
    with pytest.raises(KeyError):
        GatewayError.of("not_a_code", "m")


def test_run_too_long_is_gone():
    assert "run_too_long" not in STATUS


def test_builtin_ceilings_and_the_highest_settable_values():
    assert limits.BUILTIN == {
        "max_output_tokens": 8192,
        "timeout_seconds": 300,
        "context_window": 32768,
        "max_request_bytes": 1048576,
        "run_seconds": 315,
    }
    assert limits.HIGHEST == {
        "max_output_tokens": 1000000,
        "timeout_seconds": 3615,
        "context_window": 4194304,
        "max_request_bytes": 33554432,
        "run_seconds": 3615,
    }


def test_pin_margin_and_size_are_fixed():
    assert limits.PIN_MARGIN_SECONDS == 60
    assert limits.MAX_PIN_BYTES == 4096
