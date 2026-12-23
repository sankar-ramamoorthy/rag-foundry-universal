"""orient_repository: counts, languages, services, manifests, gaps (via /orient)."""

from __future__ import annotations

from ..validation import check_envelope, check_identity
from .common import Deps, Outcome, authorize, pin

DESCRIPTION = (
    "A first look at the approved repository: file counts, languages, services, "
    "manifests, documentation and test directories, and gaps in coverage. Some "
    "fields are heuristics; `heuristic_fields` names them. It does not read source "
    "and makes no claim beyond Foundry's evidence limits in `envelope`."
)


async def run(deps: Deps, repo_id: object, generation_id: object) -> Outcome:
    repo, gen = authorize(deps, repo_id, generation_id)
    body = await deps.client.get(repo, "orient", {"generation_id": gen})
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    return Outcome(
        {"pin": pin(deps), **body},
        body,
        "Orientation has no size parameter; report this.",
    )
