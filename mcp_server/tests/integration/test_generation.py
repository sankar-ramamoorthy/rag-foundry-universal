import json

import pytest
from textblocks import texts

from fake_foundry import GEN_ID, NEW_GEN_ID
from helpers import PIN, call, failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

CALLS = [
    ("orient_repository", {}),
    ("find_files", {"glob": "**/*"}),
    ("list_declarations", {"path": "httpx/_client.py"}),
    ("read_source", {"path": "README.md"}),
]


@pytest.mark.parametrize("style", ["product", "ingestion"])
@pytest.mark.parametrize("name,args", CALLS)
async def test_stale_turnover_stops_without_leaking_or_switching(
    server, fake, style, name, args
):
    ok(await call(server, "orient_repository", PIN))
    fake.current_generation = NEW_GEN_ID
    fake.stale_style = style
    result = await call(server, name, {**PIN, **args})
    body = failed(result)
    assert body["code"] == "approval_superseded" and body["upstream_code"] == "stale"
    everything = json.dumps(body) + "".join(texts(result))
    assert NEW_GEN_ID not in everything
    for r in fake.requests:  # the adapter never asked for the new generation
        assert r.query.get("generation_id", GEN_ID) == GEN_ID


async def test_open_reports_not_current_and_hides_the_new_generation(server, fake):
    fake.current_generation = NEW_GEN_ID
    result = await call(server, "open_repository")
    body = ok(result)
    assert body["still_current"] is False
    assert body["pin"]["generation_id"] == GEN_ID
    assert NEW_GEN_ID not in json.dumps(body) + texts(result)[0]
