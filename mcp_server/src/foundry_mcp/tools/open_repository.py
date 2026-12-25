"""open_repository: the approved repository and generation, and whether Foundry still
serves that generation. Uses /readiness, which carries no evidence envelope."""

from __future__ import annotations


from ..config import canonical_uuid
from ..errors import ToolFailure, build_failure
from ..models import Readiness, dump, parse
from .common import Deps, Outcome, pin

DESCRIPTION = (
    "Open the repository this adapter was approved for. Returns its repository id and "
    "the approved generation id (use both on every other tool), the source commit "
    "when known, and `still_current`: whether Foundry still serves the approved "
    "generation. If `still_current` is false, Foundry has moved on: reads at the "
    "approved generation will be refused and the operator must renew the approval. "
    "Takes an optional `alias`. Lists no other repository."
)


async def run(deps: Deps, alias: object = None) -> Outcome:
    approval = deps.approval
    if alias is not None and alias != approval.alias:
        raise ToolFailure(build_failure("denied"))
    body = dump(parse(Readiness, await deps.client.get(approval.repo_id, "readiness")))
    if canonical_uuid(body.get("repo_id")) != approval.repo_id:
        raise ToolFailure(build_failure("invalid_upstream"))
    current = canonical_uuid(body.get("generation_id"))
    if current is None:
        raise ToolFailure(build_failure("invalid_upstream"))
    still_current = current == approval.generation_id
    opened = pin(deps)
    upstream_commit = body.get("commit_sha")
    if still_current and isinstance(upstream_commit, str) and upstream_commit:
        if opened["commit_sha"] is None:
            opened["commit_sha"] = upstream_commit
        elif opened["commit_sha"] != upstream_commit:
            raise ToolFailure(build_failure("invalid_upstream"))
    # When the generation has moved on, the commit in the answer belongs to the
    # unapproved generation and is never reported.
    result = {"pin": opened, "alias": approval.alias, "still_current": still_current}
    return Outcome(result, result, "Open has no size parameter; report this.")
