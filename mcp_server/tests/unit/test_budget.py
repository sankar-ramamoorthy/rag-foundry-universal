import json

import pytest

from foundry_mcp.budget import EVIDENCE_BUDGET, TOTAL_BUDGET, enforce, serialized_size
from foundry_mcp.errors import ToolFailure

pytestmark = pytest.mark.unit


def test_small_result_returns_text_equal_to_structured():
    structured = {"ok": True, "text": "hi"}
    text = enforce(structured, "hi", "ask less")
    assert json.loads(text) == structured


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


def test_total_counts_structured_and_text_form_together():
    # evidence within budget but doubled form over the total budget
    rows = ["x" * 1000] * 22  # ~22 KB evidence, under 24 KiB
    structured = {"rows": rows, "pad": "p" * 21000}
    assert serialized_size(rows) <= EVIDENCE_BUDGET
    assert serialized_size(structured) <= TOTAL_BUDGET < 2 * serialized_size(structured)
    with pytest.raises(ToolFailure) as exc:
        enforce(structured, rows, "smaller limit")
    assert exc.value.payload["details"]["budget"] == "total"


def test_unicode_measured_in_utf8_bytes():
    s = "é€😀"  # 2 + 3 + 4 bytes, plus quotes
    assert serialized_size(s) == 2 + 2 + 3 + 4


def test_escaped_backslash_roundtrips_through_the_text_form():
    original = 'x = "\\u00e9"\n'
    structured = {"text": original}
    text = enforce(structured, original, "")
    assert json.loads(text)["text"] == original


def test_single_huge_line_refused_whole():
    line = "z" * (EVIDENCE_BUDGET + 10) + "\n"
    with pytest.raises(ToolFailure):
        enforce({"text": line}, line, "")
