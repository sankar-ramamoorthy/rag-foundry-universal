"""Review of slice 1: non-finite numbers, bounded bodies, error sanitization
(findings 1 to 3)."""

import asyncio
import json
import math
from typing import Any, Dict

import pytest

from src.gateway import limits, pins, routes
from src.gateway.errors import GatewayError
from tests.gateway.conftest import ADMIN, ADMIN_SECRET, CALLER, CALLER_TOKEN

PIN = "/v1/gateway/pins"
SETTINGS = "/v1/gateway/admin/settings"
JSON_HEADERS = {"Content-Type": "application/json"}


def raw_post(client, text, path=PIN, headers=CALLER, method="post"):
    return getattr(client, method)(
        path, content=text.encode(), headers={**headers, **JSON_HEADERS}
    )


def code_of(response):
    return response.json()["error"]["code"]


# --- finding 1: non-finite numbers -----------------------------------------

NON_FINITE_LITERALS = ["NaN", "Infinity", "-Infinity", "1e999", "-1e999", "1E400"]


@pytest.mark.parametrize("literal", NON_FINITE_LITERALS)
@pytest.mark.parametrize(
    "template",
    [
        '{{"model": "local", "run_seconds": 300, "timeout_seconds": {}}}',
        '{{"model": "local", "run_seconds": 300, "max_output_tokens": {}}}',
        '{{"model": "local", "run_seconds": {}}}',
        '{{"model": "local", "run_seconds": 300, "settings": {{"temperature": {}}}}}',
        '{{"model": "local", "run_seconds": 300, "settings": {{"top_p": {}}}}}',
        '{{"model": "local", "run_seconds": 300, "settings": {{"seed": {}}}}}',
    ],
)
def test_a_pin_request_with_a_non_finite_number_is_refused(client, template, literal):
    response = raw_post(client, template.format(literal))

    assert response.status_code == 422
    assert code_of(response) == "invalid_request"
    assert response.json()["foundry"]["provider_attempt"] == "not_sent"


@pytest.mark.parametrize("literal", NON_FINITE_LITERALS)
def test_an_admin_update_with_a_non_finite_number_changes_nothing(client, literal):
    before = client.put(SETTINGS, json={}, headers=ADMIN).json()

    response = raw_post(
        client,
        '{"ceilings": {"timeout_seconds": %s}}' % literal,
        SETTINGS,
        ADMIN,
        "put",
    )

    assert response.status_code == 422
    assert client.put(SETTINGS, json={}, headers=ADMIN).json() == before


def test_a_number_with_thousands_of_digits_is_refused_not_a_server_error(client):
    response = raw_post(client, '{"model": "local", "run_seconds": %s}' % ("9" * 5000))

    assert response.status_code == 422
    assert code_of(response) == "invalid_request"


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize(
    "arguments",
    [
        {"timeout_seconds": None},
        {"settings": {"temperature": None}},
        {"settings": {"top_p": None}},
    ],
)
def test_the_validation_itself_refuses_non_finite_numbers(creds, arguments, value):
    # The decoder is the first line of defence; this is the second.
    filled = json.loads(json.dumps(arguments))
    for key, inner in arguments.items():
        if isinstance(inner, dict):
            filled[key] = dict.fromkeys(inner, value)
        else:
            filled[key] = value

    with pytest.raises(GatewayError) as caught:
        pins.issue("local", run_seconds=300, **filled)

    assert caught.value.code in ("invalid_request", "over_ceiling")
    assert caught.value.status == 422


def test_finite_decimals_still_work(client):
    response = raw_post(
        client,
        '{"model": "local", "run_seconds": 300, "timeout_seconds": 12.5,'
        ' "settings": {"temperature": 0.25, "top_p": 1e-1}}',
    )

    assert response.status_code == 200
    assert response.json()["timeout_seconds"] == 12.5


# --- finding 2: bounded request bodies -------------------------------------


class FakeRequest:
    """Just enough of a request to drive the body reader, and to count what was
    consumed from it."""

    def __init__(self, chunks, declared=None):
        self.headers = {} if declared is None else {"content-length": str(declared)}
        self._chunks = chunks
        self.consumed = 0

    async def stream(self):
        for chunk in self._chunks:
            self.consumed += 1
            yield chunk

    async def body(self):  # the old path; reaching it means the whole body was read
        raise AssertionError("the body must not be buffered in one piece")


def read(request):
    return asyncio.run(routes._json_body(request))


def test_the_reader_stops_as_soon_as_the_limit_is_passed():
    chunk = b" " * 4096
    request = FakeRequest([chunk] * 10_000)  # 40 MB offered, no length declared

    with pytest.raises(GatewayError) as caught:
        read(request)

    assert caught.value.code == "request_too_large"
    assert caught.value.status == 413
    allowed = limits.MAX_CONTROL_BODY_BYTES // len(chunk) + 2
    assert request.consumed <= allowed  # not 10,000


def test_a_length_that_understates_the_body_does_not_help():
    chunk = b" " * 1000
    request = FakeRequest([chunk] * 5_000, declared=10)

    with pytest.raises(GatewayError) as caught:
        read(request)

    assert caught.value.code == "request_too_large"
    assert request.consumed <= limits.MAX_CONTROL_BODY_BYTES // len(chunk) + 2


def test_a_declared_length_over_the_limit_is_refused_without_reading():
    request = FakeRequest([b"{}"], declared=limits.MAX_CONTROL_BODY_BYTES + 1)

    with pytest.raises(GatewayError) as caught:
        read(request)

    assert caught.value.code == "request_too_large"
    assert request.consumed == 0


def test_a_body_made_of_many_small_chunks_is_read_whole():
    document = json.dumps({"model": "local", "run_seconds": 300}).encode()
    request = FakeRequest([document[i : i + 3] for i in range(0, len(document), 3)])

    assert read(request) == {"model": "local", "run_seconds": 300}


def test_a_body_exactly_at_the_limit_is_accepted():
    padding = limits.MAX_CONTROL_BODY_BYTES - len(b'{"a":""}')
    document = ('{"a":"%s"}' % ("x" * padding)).encode()
    assert len(document) == limits.MAX_CONTROL_BODY_BYTES

    assert read(FakeRequest([document]))["a"].startswith("x")


def test_a_streamed_oversized_body_is_a_413_over_http(client):
    def generate():
        for _ in range(200):
            yield b" " * 1024  # chunked, so no Content-Length is sent

    response = client.post(PIN, content=generate(), headers={**CALLER, **JSON_HEADERS})

    assert response.status_code == 413
    assert code_of(response) == "request_too_large"


def test_an_oversized_body_with_a_bad_token_is_still_refused_before_reading(client):
    big = b" " * (limits.MAX_CONTROL_BODY_BYTES + 10)
    response = client.post(PIN, content=big, headers={"Authorization": "Bearer nope"})

    assert response.status_code == 401  # authentication comes first


# --- finding 3: error sanitization -----------------------------------------


def field_of(response):
    return response.json()["error"].get("field")


def test_an_unknown_pin_field_is_bounded_and_clean(client):
    name = "x" * 500
    response = client.post(
        PIN, json={"model": "local", "run_seconds": 300, name: 1}, headers=CALLER
    )

    assert code_of(response) == "invalid_request"
    assert len(field_of(response)) <= 64
    assert name not in response.text


def test_a_secret_used_as_a_field_name_is_not_echoed(client):
    for secret, path, headers, method in (
        (CALLER_TOKEN, PIN, CALLER, "post"),
        (ADMIN_SECRET, SETTINGS, ADMIN, "put"),
    ):
        body = {"model": "local", "run_seconds": 300} if method == "post" else {}
        body[secret] = 1
        response = getattr(client, method)(path, json=body, headers=headers)

        assert response.status_code == 422
        assert secret not in response.text
        assert secret not in (field_of(response) or "")


def test_a_secret_inside_a_nested_setting_name_is_not_echoed(client):
    response = client.post(
        PIN,
        json={
            "model": "local",
            "run_seconds": 300,
            "settings": {CALLER_TOKEN: 1},
        },
        headers=CALLER,
    )

    assert response.status_code == 422
    assert CALLER_TOKEN not in response.text


def test_a_secret_in_an_approval_name_is_not_echoed_in_the_message(client):
    for key in ("approve", "withdraw"):
        response = client.put(
            SETTINGS,
            json={key: [{"kind": "alias", "name": ADMIN_SECRET}]},
            headers=ADMIN,
        )

        assert response.status_code == 422
        assert ADMIN_SECRET not in response.text


def test_control_characters_and_markup_in_field_names_are_neutralised(client):
    name = "bad\r\nname<script>\x00\x1b[31m"
    response = client.post(
        PIN, json={"model": "local", "run_seconds": 300, name: 1}, headers=CALLER
    )

    field = field_of(response)
    assert field.isascii() and field.isprintable()
    assert "<" not in field and ">" not in field


def test_a_long_model_name_does_not_inflate_the_message(client):
    response = client.post(
        PIN, json={"model": "m" * 5000, "run_seconds": 300}, headers=CALLER
    )

    assert response.status_code == 422
    assert len(response.text) < 1000


def test_ordinary_field_names_still_say_which_field(client):
    response = client.post(
        PIN,
        json={"model": "local", "run_seconds": 300, "settings": {"top_p": 5}},
        headers=CALLER,
    )

    assert field_of(response) == "settings.top_p"
    over = client.post(
        PIN, json={"model": "local", "run_seconds": 99999}, headers=CALLER
    )
    assert field_of(over) == "run_seconds"
    assert over.json()["error"]["limit"] == 315


def test_the_signed_pin_is_returned_unmodified(client):
    response = client.post(
        PIN, json={"model": "local", "run_seconds": 300}, headers=CALLER
    )

    pin = response.json()["pin"]
    assert pin.startswith("fp1.") and "REDACTED" not in pin.upper()
    assert pins.verify(pin).name == "local"


# --- provider-specific settings (review follow-up) --------------------------


def approve(client, name):
    response = client.put(
        SETTINGS, json={"approve": [{"kind": "alias", "name": name}]}, headers=ADMIN
    )
    assert response.status_code == 200


def test_a_setting_the_provider_cannot_apply_is_refused_not_dropped(client):
    approve(client, "fast")  # anthropic: the Messages API has no seed

    response = client.post(
        PIN,
        json={"model": "fast", "run_seconds": 300, "settings": {"seed": 7}},
        headers=CALLER,
    )

    assert response.status_code == 422
    assert code_of(response) == "unsupported_setting"
    assert field_of(response) == "settings.seed"
    assert response.json()["foundry"]["provider_attempt"] == "not_sent"


@pytest.mark.parametrize("alias", ["grok", "local"])
def test_providers_that_take_a_seed_accept_it(client, alias):
    if alias != "local":
        approve(client, alias)

    response = client.post(
        PIN,
        json={"model": alias, "run_seconds": 300, "settings": {"seed": 7}},
        headers=CALLER,
    )

    assert response.status_code == 200


def test_anthropic_still_accepts_the_settings_it_supports(client):
    approve(client, "fast")

    response = client.post(
        PIN,
        json={
            "model": "fast",
            "run_seconds": 300,
            "settings": {"temperature": 0.5, "reasoning": "default"},
        },
        headers=CALLER,
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "setting",
    [{"reasoning": "off"}, {"context_window": 4096}],
)
@pytest.mark.parametrize("alias", ["fast", "grok"])
def test_ollama_only_settings_are_refused_on_hosted_routes(client, alias, setting):
    approve(client, alias)

    response = client.post(
        PIN,
        json={"model": alias, "run_seconds": 300, "settings": setting},
        headers=CALLER,
    )

    assert code_of(response) == "unsupported_setting"


# --- very large integers (review of 38eef7e, correction 1) ------------------

HUGE = 10**400  # math.isfinite(HUGE) raises OverflowError


@pytest.mark.parametrize(
    "arguments",
    [
        {"timeout_seconds": HUGE},
        {"timeout_seconds": -HUGE},
        {"max_output_tokens": HUGE},
        {"settings": {"temperature": HUGE}},
        {"settings": {"temperature": -HUGE}},
        {"settings": {"top_p": HUGE}},
        {"settings": {"top_p": -HUGE}},
        {"settings": {"seed": HUGE}},
        {"settings": {"context_window": HUGE}},
        {"run_seconds": HUGE},
    ],
)
def test_a_400_digit_integer_is_a_controlled_client_error(client, arguments):
    body = {"model": "local", "run_seconds": 300, **arguments}
    text = json.dumps(body)
    assert len(str(HUGE)) == 401

    response = raw_post(client, text)

    assert response.status_code == 422
    assert code_of(response) in ("invalid_request", "over_ceiling")
    assert response.json()["foundry"]["provider_attempt"] == "not_sent"


@pytest.mark.parametrize("value", [HUGE, -HUGE])
@pytest.mark.parametrize(
    "arguments",
    [
        {"timeout_seconds": None},
        {"settings": {"temperature": None}},
        {"settings": {"top_p": None}},
    ],
)
def test_the_validation_itself_handles_huge_integers(creds, arguments, value):
    filled: Dict[str, Any] = {
        key: (dict.fromkeys(inner, value) if isinstance(inner, dict) else value)
        for key, inner in arguments.items()
    }

    with pytest.raises(GatewayError) as caught:
        pins.issue("local", run_seconds=300, **filled)

    assert caught.value.status == 422


def test_a_huge_integer_in_an_admin_update_changes_nothing(client):
    before = client.put(SETTINGS, json={}, headers=ADMIN).json()

    response = raw_post(
        client, '{"ceilings": {"timeout_seconds": %d}}' % HUGE, SETTINGS, ADMIN, "put"
    )

    assert response.status_code == 422
    assert client.put(SETTINGS, json={}, headers=ADMIN).json() == before


def test_ordinary_integers_are_still_numbers(client):
    response = client.post(
        PIN,
        json={
            "model": "local",
            "run_seconds": 300,
            "timeout_seconds": 30,
            "settings": {"temperature": 1, "top_p": 1},
        },
        headers=CALLER,
    )

    assert response.status_code == 200
