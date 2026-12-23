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


def _quotes(count: int) -> dict:
    return {"ok": True, "text": '"' * count}


def largest_accepted_quote_count(request_id) -> int:
    """The most quotes a result may hold and still pass the total budget."""
    low, high = 0, 12_000  # evidence stays under 24 KiB throughout
    while low < high:
        mid = (low + high + 1) // 2
        try:
            enforce(_quotes(mid), "x", "", request_id)
            low = mid
        except ToolFailure:
            high = mid - 1
    return low


def test_the_request_id_is_part_of_the_measured_size():
    """Regression (review of PR #574, second pass): JSON-RPC ids may be strings of any
    length, so a worst-case *integer* assumption undercounted. A real stdio run with a
    64-character string id was 65,557 bytes on the wire against 65,534 calculated."""
    result = enforce(_quotes(10), "x", "", 1)
    small = wire_size(result, 1)
    assert wire_size(result, "x" * 64) == small - 1 + 64 + 2  # int 1 -> 64-char string
    assert wire_size(result, "5") == small + 2  # a string id costs its quotes
    assert wire_size(result, "x" * 5000) > small + 4900


def test_a_result_at_the_limit_for_a_small_id_is_refused_for_a_long_string_id():
    n = largest_accepted_quote_count(1)
    enforce(_quotes(n), "x", "", 1)  # accepted with a small integer id
    with pytest.raises(ToolFailure) as exc:
        enforce(_quotes(n), "x", "", "x" * 64)  # the review's 64-character string id
    details = exc.value.payload["details"]
    assert details["budget"] == "total" and details["measured_bytes"] > TOTAL_BUDGET
    with pytest.raises(ToolFailure):
        enforce(_quotes(n), "x", "", "y" * 5000)
    # and the largest count shrinks as the id grows: nothing is assumed about the id
    assert largest_accepted_quote_count("x" * 64) < n


def test_without_a_known_id_the_measure_stays_conservative_for_integers():
    result = enforce(_quotes(10), "x", "")
    assert wire_size(result) >= wire_size(result, 123456789)
