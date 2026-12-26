import json
import re

import pytest
from textblocks import texts

from fake_foundry import GEN_ID, NEW_GEN_ID
from foundry_mcp.errors import (
    approval_revoked,
    build_failure,
    from_product_error,
    to_result,
)

pytestmark = pytest.mark.unit

UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def body(code, details=None, message="upstream words " + NEW_GEN_ID):
    return {"error": {"code": code, "message": message, "details": details or {}}}


def test_stale_becomes_approval_superseded_and_keeps_upstream_code():
    f = from_product_error(
        409,
        body(
            "stale",
            {
                "current_generation_id": NEW_GEN_ID,
                "generation_id": NEW_GEN_ID,
                "expected_generation_id": GEN_ID,
            },
        ),
    )
    assert f["code"] == "approval_superseded" and f["upstream_code"] == "stale"
    dumped = json.dumps(f)
    assert NEW_GEN_ID not in dumped and "upstream words" not in dumped
    assert f["details"] == {}


@pytest.mark.parametrize(
    "key",
    [
        "current_generation_id",
        "generation_id",
        "expected_generation_id",
        "anything_else",
    ],
)
def test_generation_identifiers_dropped_under_every_key(key):
    for code in ("resource_limit", "not_found", "unavailable", "invalid_range"):
        f = from_product_error(400, body(code, {key: NEW_GEN_ID, "max_lines": 500}))
        assert NEW_GEN_ID not in json.dumps(f)


def test_resource_limit_keeps_numbers_only():
    f = from_product_error(
        413,
        body(
            "resource_limit",
            {
                "limit_type": "lines",
                "max_lines": 500,
                "requested_lines": 900,
                "path": "secret/place.py",
                "note": "x" * 50,
            },
        ),
    )
    assert f["code"] == "upstream" and f["upstream_code"] == "resource_limit"
    assert f["details"] == {
        "limit_type": "lines",
        "max_lines": 500,
        "requested_lines": 900,
    }


def test_withheld_reason_kept_only_when_in_closed_set():
    ok = from_product_error(404, body("unavailable", {"reason": "credential_detected"}))
    assert ok["details"] == {"reason": "credential_detected"}
    bad = from_product_error(
        404, body("unavailable", {"reason": "see /home/x/.ssh/id"})
    )
    assert bad["details"] == {}


def test_unknown_or_malformed_error_is_invalid_upstream():
    assert from_product_error(500, body("weird"))["code"] == "invalid_upstream"
    assert from_product_error(500, {"nope": 1})["code"] == "invalid_upstream"
    assert from_product_error(500, "text")["code"] == "invalid_upstream"


def test_messages_are_adapter_written_not_forwarded():
    f = from_product_error(404, body("not_found", message="/etc/passwd leaked"))
    assert "passwd" not in json.dumps(f)


def test_failure_result_is_explicit_error_with_structured_content():
    result = to_result(build_failure("denied"))
    assert result.is_error is True
    assert result.structured_content["code"] == "denied"
    assert json.loads(texts(result)[0]) == result.structured_content


def test_unknown_upstream_code_not_forwarded():
    assert build_failure("upstream", upstream_code="surprise")["upstream_code"] is None


# --- spec 031: the two codes the approval store adds ---------------------------


def test_revoked_names_only_the_alias_it_was_given():
    f = approval_revoked("httpx-dev")
    assert f["code"] == "approval_revoked" and f["details"] == {}
    assert "foundry-mcp approve httpx-dev`" in f["recovery"]
    assert not UUID_TEXT.search(json.dumps(f))
    assert "httpx-dev" not in f["message"]


def test_revoked_without_an_alias_names_no_repository():
    assert "foundry-mcp approve <name>`" in approval_revoked(None)["recovery"]


def test_an_alias_cannot_add_to_the_command():
    f = approval_revoked("a`; rm -rf ~")
    assert "foundry-mcp approve 'a`; rm -rf ~'`" in f["recovery"]


def test_invalid_approvals_say_what_to_run_and_nothing_about_the_store():
    f = build_failure("approvals_invalid")
    assert "foundry-mcp doctor" in f["recovery"]
    assert "foundry-mcp approve <name>" in f["recovery"]
    assert f["upstream_code"] is None and f["details"] == {}
