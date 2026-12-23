"""orient_repository: counts, languages, services, manifests, gaps (via /orient)."""

from __future__ import annotations

from ..models import Orient, dump, parse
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
    upstream = await deps.client.get(repo, "orient", {"generation_id": gen})
    body = dump(parse(Orient, upstream))
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    # Adapter-owned fields come last and cannot be set by the upstream body.
    return Outcome(
        {**body, "pin": pin(deps)},
        body,
        "Orientation has no size parameter; report this.",
    )
