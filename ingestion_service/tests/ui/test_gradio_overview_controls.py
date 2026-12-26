"""Gradio sends query mode and independent overview controls per request."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from src.ui.gradio_app import (
    build_ui,
    submit_rag_query,
    submit_simple_rag_query,
)


pytestmark = pytest.mark.unit


def _sent_payload(*args):
    response = MagicMock()
    response.json.return_value = {"answer": "ok", "sources": []}
    with patch("src.ui.gradio_app.requests.post", return_value=response) as post:
        answer = submit_rag_query("question", "repo-1", 10, None, None, *args)
    assert "ok" in answer
    return post.call_args.kwargs["json"]


def test_normal_mode_defaults_to_off_and_omits_claim_type():
    payload = _sent_payload()
    assert "claim_type" not in payload
    assert payload["repository_overview_claim_selection_enabled"] is False
    assert payload["repository_overview_structured_answers_enabled"] is False
    assert payload["repository_overview_canonical_selection_enabled"] is False


def test_overview_mode_sends_exact_frozen_candidate_combination():
    payload = _sent_payload("repository_overview", True, True, False)
    assert payload["claim_type"] == "repository_overview"
    assert payload["repository_overview_claim_selection_enabled"] is True
    assert payload["repository_overview_structured_answers_enabled"] is True
    assert payload["repository_overview_canonical_selection_enabled"] is False


def test_canonical_control_is_independent():
    payload = _sent_payload("repository_overview", False, False, True)
    assert payload["repository_overview_claim_selection_enabled"] is False
    assert payload["repository_overview_structured_answers_enabled"] is False
    assert payload["repository_overview_canonical_selection_enabled"] is True


def test_overview_answer_shows_server_confirmed_effective_controls():
    response = MagicMock()
    response.json.return_value = {
        "answer": "repo answer", "sources": [],
        "retrieval_plan": {"repository_overview_controls": {
            "claim_selection_enabled": True,
            "structured_answers_enabled": True,
            "canonical_selection_enabled": False,
        }},
    }
    with patch("src.ui.gradio_app.requests.post", return_value=response):
        output = submit_rag_query(
            "question", "repo-1", 10, None, None,
            "repository_overview", True, True, False,
        )
    assert "claim selection True" in output
    assert "structured answers True" in output
    assert "canonical selection False" in output


def test_overview_answer_discloses_missing_server_confirmation():
    response = MagicMock()
    response.json.return_value = {"answer": "repo answer", "sources": []}
    with patch("src.ui.gradio_app.requests.post", return_value=response):
        output = submit_rag_query(
            "question", "repo-1", 10, None, None, "repository_overview"
        )
    assert "server confirmation unavailable" in output


def test_ui_controls_default_off_and_feed_rag_callback():
    ui = build_ui()
    components = {
        item["id"]: item["props"] for item in ui.config["components"]
    }
    expected = {
        "Query mode": "normal",
        "Maximum evidence bytes": 4096,
        "Overview claim selection": False,
        "Structured repository answers": False,
        "Canonical source selection": False,
    }
    for label, value in expected.items():
        assert any(
            props.get("label") == label and props.get("value") == value
            for props in components.values()
        )
    rag_handler = next(
        item for item in ui.config["dependencies"]
        if item.get("api_name") == "submit_rag_query"
    )
    connected = {components[item].get("label") for item in rag_handler["inputs"]}
    assert (set(expected) | {"Evidence budget", "Maximum evidence bytes"}) <= connected


@pytest.mark.parametrize("mode", ["auto", "compact", "custom"])
def test_repository_query_budget(mode):
    payload = _sent_payload("rag", False, False, False, mode, 8192)
    assert payload["context_mode"] == mode and payload["execution_mode"] == "rag"
    if mode == "custom":
        assert payload["max_evidence_bytes"] == 8192
    else:
        assert "max_evidence_bytes" not in payload


def test_custom_displays_serving_model_and_actual_evidence():
    response = MagicMock()
    response.json.return_value = {
        "answer": "answer", "model_used": "ollama/smaller", "fallback_from": "primary",
        "retrieval_plan": {"evidence_budget": {
            "requested_evidence_bytes": 8192, "delivered_evidence_bytes": 2954,
        }},
    }
    with patch("src.ui.gradio_app.requests.post", return_value=response):
        output = submit_rag_query("question", "repo", 10, None, None,
                                  context_mode="custom", max_evidence_bytes=8192)
    assert "requested 8,192 bytes · used 2,954 bytes" in output
    assert "ollama/smaller" in output and "fell back from primary" in output


def test_custom_capacity_failure_explains_retry():
    response = MagicMock(status_code=413)
    response.json.return_value = {"detail": {
        "error": "capacity", "detail": "candidate has no verified capacity profile",
    }}
    response.raise_for_status.side_effect = requests.HTTPError(response=response)
    with patch("src.ui.gradio_app.requests.post", return_value=response) as post:
        answer = submit_rag_query(
            "query", "repo-1", 10, None, None,
            context_mode="custom", max_evidence_bytes=8192,
        )
    assert "4,096" in answer and "Auto" in answer and "different model" in answer
    post.assert_called_once()


@pytest.mark.parametrize(
    "body",
    [
        {"search_incomplete": True},
        {"retrieval_plan": {"search_incomplete": True}},
    ],
)
def test_unfinished_search_is_stated_above_the_answer(body):
    """#176: "nothing found" must not read as a finished search."""
    response = MagicMock()
    response.json.return_value = {"answer": "ok", "sources": [], **body}
    with patch("src.ui.gradio_app.requests.post", return_value=response):
        code = submit_rag_query("q", "repo-1", 10, None, None)
        documents = submit_simple_rag_query("q", 10, None, None)
    for shown in (code, documents):
        assert "search did not finish" in shown
        assert shown.index("search did not finish") < shown.index("ok")


def test_finished_search_adds_no_notice():
    response = MagicMock()
    response.json.return_value = {
        "answer": "ok", "sources": [], "search_incomplete": False,
    }
    with patch("src.ui.gradio_app.requests.post", return_value=response):
        shown = submit_simple_rag_query("q", 10, None, None)
    assert "did not finish" not in shown
