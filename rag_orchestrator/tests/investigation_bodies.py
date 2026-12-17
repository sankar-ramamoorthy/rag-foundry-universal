# rag_orchestrator/tests/investigation_bodies.py
"""
Example bodies of the investigation service, shared by the adapter tests, the
contract tests and scripts/check_investigation_contract.py (spec 023), so the
tests exercise exactly the shapes that are checked. Synthetic; no pytest import.
"""

REPO = "00000000-0000-4000-8000-000000000001"
GEN = "00000000-0000-4000-8000-000000000002"
OTHER = "00000000-0000-4000-8000-000000000003"
RUN = "11111111-1111-4111-8111-111111111111"
ALIAS = "alias-one"


def citation(cid="c1", **over):
    base = {
        "id": cid,
        "read": 0,
        "repo_id": REPO,
        "generation_id": GEN,
        "commit_sha": None,
        "path": "app/auth.py",
        "start_line": 10,
        "end_line": 14,
        "text_sha256": "a" * 64,
    }
    base.update(over)
    return base


def active(status="running", **over):
    base = {
        "run_id": RUN,
        "status": status,
        "created_at": "2026-11-24T20:00:00Z",
        "updated_at": "2026-11-24T20:00:05Z",
        "repo_id": REPO,
        "model_alias": ALIAS,
        "evidence_mode": "live",
    }
    base.update(over)
    return base


def completed(**over):
    body = {
        **active("completed"),
        "updated_at": "2026-11-24T20:01:00Z",
        "record_id": "r" * 16,
        "provenance": {
            "repo_id": REPO,
            "generation_id": GEN,
            "commit_sha": None,
            "client_kind": "http",
            "base_url_sha256": "b" * 64,
        },
        "stop_reason": "finished",
        "answer": {
            "completion": "partial",
            "findings": [
                {"statement": "Reset is in auth.py.", "citations": [citation()]}
            ],
            "unresolved": ["email template not read"],
            "limitations": ["one file read"],
            "unsupported": [],
            "rejected_citations": [],
            "stop_reason": "repeated_action",
        },
    }
    body.update(over)
    return body


def rejected():
    return {
        "finding_statement": "Mail is sent by auth.py.",
        "reference": {"read": 0, "start_line": 1, "end_line": 2},
        "reason": "the cited lines were not read",
    }


def error(code, message="m", **detail):
    return {"detail": {"code": code, "message": message, **detail}}


def examples():
    """(definition name, body) for every response shape Foundry reads."""
    with_rejections = completed()
    with_rejections["answer"]["rejected_citations"] = [rejected()]
    with_rejections["answer"]["unsupported"] = [
        {"statement": "It also sends mail.", "reasons": ["not read"]}
    ]
    return [
        ("SubmitResponse", {"run_id": RUN, "status": "queued"}),
        ("ActiveInvestigation", active("queued")),
        ("ActiveInvestigation", active("running")),
        ("CompletedInvestigation", completed()),
        ("CompletedInvestigation", with_rejections),
        ("FailedInvestigation", active("failed", failure={"code": "llm_unavailable"})),
        ("CancelledInvestigation", active("cancelled")),
        (
            "CitationResponse",
            {"citation": citation(), "text": "x\n", "evidence_mode": "live"},
        ),
        ("Error", error("run_in_progress")),
        ("Error", error("unavailable_selection", field="model_alias")),
        ("Error", error("unavailable_selection", field="repo_id")),
        ("Error", error("unavailable_selection", field="llm_endpoint")),
        ("Error", error("unavailable_selection")),
        # Gateway setting names pass through as they are; clients accept them.
        ("Error", error("unsupported_setting", field="max_output_tokens")),
        ("Error", error("over_ceiling", field="run_seconds", limit=300)),
        ("Error", error("over_ceiling", field="wall_seconds", limit=300)),
    ]
