import json

import pytest

from fake_foundry import GEN_ID, REPO_ID, approval_data
from foundry_mcp.config import ConfigError, load_approval, parse_approval

pytestmark = pytest.mark.unit


def test_valid_record_is_canonicalised():
    rec = parse_approval(
        approval_data(repo_id=REPO_ID.upper(), foundry_origin="http://h:8004/")
    )
    assert rec.repo_id == REPO_ID and rec.generation_id == GEN_ID
    assert rec.foundry_origin == "http://h:8004"


@pytest.mark.parametrize(
    "field",
    [
        "alias",
        "repo_id",
        "generation_id",
        "disclosure_destination",
        "approved_at",
        "foundry_origin",
    ],
)
def test_each_required_field_is_required_and_named(field):
    data = approval_data()
    del data[field]
    with pytest.raises(ConfigError) as exc:
        parse_approval(data)
    assert field in str(exc.value)


def test_commit_is_optional():
    data = approval_data()
    del data["commit_sha"]
    assert parse_approval(data).commit_sha is None


@pytest.mark.parametrize(
    "origin",
    [
        "foundry.test",
        "http://h/path",
        "http://h/?q=1",
        "http://h/#f",
        "http://user:pw@h",
        "ftp://h",
        "http://",
        "",
    ],
)
def test_bad_origin_refused_without_echoing_it(origin):
    with pytest.raises(ConfigError) as exc:
        parse_approval(approval_data(foundry_origin=origin))
    assert origin not in str(exc.value) or origin == ""


@pytest.mark.parametrize("field", ["repo_id", "generation_id"])
def test_uuid_fields_must_be_uuids(field):
    with pytest.raises(ConfigError):
        parse_approval(approval_data(**{field: "not-a-uuid"}))


def test_timestamp_must_parse():
    with pytest.raises(ConfigError):
        parse_approval(approval_data(approved_at="yesterday"))


def test_path_has_no_default(monkeypatch):
    with pytest.raises(ConfigError):
        load_approval(None)


def test_load_from_file_and_bad_files(tmp_path):
    ok = tmp_path / "a.json"
    ok.write_text(json.dumps(approval_data()), encoding="utf-8")
    assert load_approval(ok).alias == "httpx-dev"
    bad = tmp_path / "b.json"
    bad.write_text("{nope", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_approval(bad)
    with pytest.raises(ConfigError):
        load_approval(tmp_path / "missing.json")


def test_structural_metadata_approval_defaults_to_off_and_must_be_a_boolean():
    assert parse_approval(approval_data()).structural_metadata_approved is False
    on = parse_approval(approval_data(structural_metadata_approved=True))
    assert on.structural_metadata_approved is True
    for bad in ("true", 1, None, "yes"):
        with pytest.raises(ConfigError):
            parse_approval(approval_data(structural_metadata_approved=bad))
