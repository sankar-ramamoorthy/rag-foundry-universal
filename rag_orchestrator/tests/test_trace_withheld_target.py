"""#548 T016: the trace names a withheld target and never calls it external."""

import pytest

from src.retrieval.trace_impact import _placeholder_reason

pytestmark = pytest.mark.unit


def test_a_withheld_target_is_named():
    reason = _placeholder_reason({"target_withheld": "pkg/vault.py"})
    assert "pkg/vault.py" in reason and "content is not stored" in reason
    assert "external" not in reason


@pytest.mark.parametrize("edge", [None, {}, {"confidence": 0.0}])
def test_an_unbound_target_is_not_called_external(edge):
    assert "external" not in _placeholder_reason(edge)
