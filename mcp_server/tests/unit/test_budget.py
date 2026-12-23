import json

import pytest
from textblocks import texts

from foundry_mcp.budget import (
    EVIDENCE_BUDGET,
    TOTAL_BUDGET,
    enforce,
    serialized_size,
    wire_size,
)
from foundry_mcp.errors import ToolFailure

pytestmark = pytest.mark.unit


def test_small_result_has_text_equal_to_structured():
    structured = {"ok": True, "text": "hi"}
    result = enforce(structured, "hi", "ask less")
    assert result.structured_content == structured
    assert json.loads(texts(result)[0]) == structured


def test_evidence_over_budget_refused_with_numbers_and_nothing_clipped():
    big = "a" * (EVIDENCE_BUDGET + 1)
    with pytest.raises(ToolFailure) as exc:
        enforce({"text": big}, big, "fewer lines")
    p = exc.value.payload
    assert p["code"] == "budget_exceeded"
    assert p["details"]["budget"] == "evidence"
    assert p["details"]["limit_bytes"] == EVIDENCE_BUDGET
    assert p["details"]["measured_bytes"] > EVIDENCE_BUDGET
    assert p["recovery"] == "fewer lines"


def test_total_counts_the_whole_response_not_each_form_separately():
    rows = ["x" * 1000] * 22  # about 22 KB evidence, under 24 KiB
    structured = {"rows": rows, "pad": "p" * 21000}
    assert serialized_size(rows) <= EVIDENCE_BUDGET
    with pytest.raises(ToolFailure) as exc:
        enforce(structured, rows, "smaller limit")
    assert exc.value.payload["details"]["budget"] == "total"


def test_escape_heavy_content_is_measured_with_its_nested_escaping():
    """Regression (review of PR #574, FR-024): the text block holds the structured
    JSON as a *string inside the message*, so every quote and backslash in it is
    escaped a second time. An escape-heavy read whose two forms were each 'under'
    the limit produced a 73,023-byte response against the 65,536-byte limit."""
    source = '"' * 11_900  # evidence: 11,902 bytes, well under 24 KiB
    structured = {"ok": True, "text": source}
    separately = serialized_size(structured) * 2  # what the old measure computed
    assert separately <= TOTAL_BUDGET  # the old measure accepted it
    with pytest.raises(ToolFailure) as exc:
        enforce(structured, source, "fewer lines")
    details = exc.value.payload["details"]
    assert details["budget"] == "total"
    assert details["measured_bytes"] > TOTAL_BUDGET


def test_measured_size_is_the_real_wire_size_of_what_is_returned():
    source = 'say "hi"\\n\t' * 400
    structured = {"ok": True, "text": source}
    result = enforce(structured, source, "")
    measured = wire_size(result)
    assert measured <= TOTAL_BUDGET
    # the nested text block is escaped again, so the whole is well over twice the
    # naive one-form size of the escape-heavy text
    assert measured > 2 * serialized_size(source)


def test_unicode_measured_in_utf8_bytes():
    s = "é€😀"  # 2 + 3 + 4 bytes, plus quotes
    assert serialized_size(s) == 2 + 2 + 3 + 4


def test_escaped_backslash_roundtrips_through_the_text_form():
    original = 'x = "\\u00e9"\n'
    result = enforce({"text": original}, original, "")
    assert json.loads(texts(result)[0])["text"] == original


def test_single_huge_line_refused_whole():
    line = "z" * (EVIDENCE_BUDGET + 10) + "\n"
    with pytest.raises(ToolFailure):
        enforce({"text": line}, line, "")
