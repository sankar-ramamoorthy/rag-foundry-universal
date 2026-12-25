"""#608: a credential in a repository address is used to clone and nowhere else.

Covers spec 026 FR-016, FR-023, FR-024 and SC-011. The values below are
made up.
"""
import logging
import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from src.api.v1 import codebase_ingest
from src.api.v1.repos import build_repo_summary
from src.core.codebase.identity import build_repo_id
from src.core.repo_address import UnreadableAddress, strip_credentials

pytestmark = pytest.mark.unit

SECRET = "s3cr3tVALUE"


@pytest.mark.parametrize(
    ("address", "clean"),
    [
        (f"https://user:{SECRET}@host.test/o/r.git", "https://host.test/o/r.git"),
        (f"https://{SECRET}@host.test/o/r", "https://host.test/o/r"),
        (f"HTTP://user:{SECRET}@host.test:8443/o/r", "HTTP://host.test:8443/o/r"),
        (f"https://u:p@{SECRET}@host.test/o/r", "https://host.test/o/r"),
        (f"https://host.test/o/r?access_token={SECRET}", "https://host.test/o/r"),
        (
            f"https://host.test/o/r?ref=main&private_token={SECRET}",
            "https://host.test/o/r?ref=main",
        ),
        (f"https://host.test/o/r#token={SECRET}", "https://host.test/o/r"),
        (f"ssh://git:{SECRET}@host.test/o/r", "ssh://git@host.test/o/r"),
        (f"git:{SECRET}@host.test:o/r.git", "git@host.test:o/r.git"),
        (f"git+https://{SECRET}@host.test/o/r", "git+https://host.test/o/r"),
        (f"hg::https://{SECRET}@host.test/o/r", "hg::https://host.test/o/r"),
        (f"  https://{SECRET}@host.test/o/r ", "https://host.test/o/r"),
    ],
)
def test_credential_is_removed(address, clean):
    assert strip_credentials(address) == clean


@pytest.mark.parametrize(
    "address",
    [
        "https://host.test/o/r.git",
        " https://Host.test/o/r/ ",
        "https://host.test:8443/o/r?ref=main",
        "ssh://git@host.test/o/r",
        "git@host.test:o/r.git",
        "file:///fixtures/r",
        "/fixtures/a@b/r",
        r"C:\work\user@host\r",
        "https://host.test/o/r@v2",
    ],
)
def test_address_without_a_credential_is_returned_unchanged(address):
    assert strip_credentials(address) == address


@pytest.mark.parametrize(
    "address",
    [
        f"https://user:{SECRET}/x@host.test/o/r",
        f"https://user:{SECRET}#x@host.test/o/r",
        f"https://user:{SECRET}?x@host.test/o/r",
        f"https://user:12/34@host.test/o/r?k={SECRET}",
    ],
)
def test_address_that_cannot_be_separated_safely_is_refused(address):
    with pytest.raises(UnreadableAddress) as exc_info:
        strip_credentials(address)
    assert SECRET not in str(exc_info.value)


def test_identity_ignores_the_credential_and_keeps_existing_ids():
    clean = "https://host.test/o/r"
    expected = str(uuid.uuid5(uuid.NAMESPACE_URL, clean))

    assert build_repo_id(clean + ".git") == expected
    assert build_repo_id(f"https://user:{SECRET}@host.test/o/r.git") == expected
    assert build_repo_id("https://rotated@host.test/o/r") == expected


def _submit(address):
    submit = MagicMock()
    with (
        patch.object(codebase_ingest, "submit_ingestion", submit),
        patch.object(codebase_ingest, "db_utils") as db_utils,
    ):
        db_utils.list_ingestion_ids_for_repo.return_value = []
        codebase_ingest.ingest_repo(git_url=address, local_path=None)
    return submit.call_args.kwargs


def test_accepted_request_stores_the_clean_address_and_clones_the_given_one():
    address = f"https://user:{SECRET}@host.test/o/r.git"

    kwargs = _submit(address)

    assert SECRET not in repr(kwargs["metadata"])
    assert kwargs["metadata"]["git_url"] == "https://host.test/o/r.git"
    assert kwargs["metadata"]["display_name"] == "o/r"
    assert kwargs["repo_id"] == build_repo_id("https://host.test/o/r")
    assert kwargs["prepare"]()["git_url"] == address


def test_unreadable_address_is_a_400_that_does_not_echo_it():
    submit = MagicMock()
    with patch.object(codebase_ingest, "submit_ingestion", submit):
        with pytest.raises(codebase_ingest.HTTPException) as exc_info:
            codebase_ingest.ingest_repo(
                git_url=f"https://user:{SECRET}/x@host.test/o/r", local_path=None
            )

    assert exc_info.value.status_code == 400
    assert SECRET not in str(exc_info.value.detail)
    submit.assert_not_called()


def test_records_under_a_credential_derived_id_are_reported_not_rekeyed(caplog):
    address = f"https://user:{SECRET}@host.test/o/r"
    old_id = str(uuid.uuid5(uuid.NAMESPACE_URL, address.lower()))
    with (
        patch.object(codebase_ingest, "submit_ingestion", MagicMock()),
        patch.object(codebase_ingest, "db_utils") as db_utils,
        caplog.at_level(logging.WARNING),
    ):
        db_utils.list_ingestion_ids_for_repo.return_value = ["earlier"]
        codebase_ingest.ingest_repo(git_url=address, local_path=None)

    db_utils.list_ingestion_ids_for_repo.assert_called_once_with(old_id)
    assert old_id in caplog.text
    assert SECRET not in caplog.text


def test_failed_clone_leaves_the_credential_out_of_logs_and_the_record(caplog):
    """A real clone against a closed local port, so git's own message is used."""
    address = (
        f"http://user:{SECRET}@127.0.0.1:1/o/r.git?access_token={SECRET}"
    )
    status = MagicMock()
    with (
        patch.object(codebase_ingest, "SessionLocal", MagicMock()),
        patch.object(codebase_ingest, "StatusManager", return_value=status),
        patch.object(
            codebase_ingest,
            "_resolve_reuse_eligibility",
            return_value=(None, False, {}, False),
        ),
        caplog.at_level(logging.DEBUG),
    ):
        codebase_ingest._background_ingest_repo(
            uuid.uuid4(), address, None, None
        )

    error = status.mark_failed.call_args.kwargs["error"]
    assert "clone" in error.lower()
    assert SECRET not in error
    assert SECRET not in caplog.text


def test_listing_hides_a_credential_stored_before_this_fix():
    summary = build_repo_summary(
        {
            "repo_id": "a" * 36,
            "ingestion_id": "b",
            "status": "completed",
            "created_at": datetime.now(UTC),
            "file_count": 1,
            "node_count": 1,
            "ingestion_metadata": {
                "git_url": f"https://user:{SECRET}@host.test/o/r.git"
            },
        }
    )

    assert summary.git_url == "https://host.test/o/r.git"
    assert SECRET not in summary.model_dump_json()


def test_listing_withholds_an_unreadable_stored_address():
    summary = build_repo_summary(
        {
            "repo_id": "a" * 36,
            "ingestion_id": "b",
            "status": "completed",
            "created_at": datetime.now(UTC),
            "file_count": 1,
            "node_count": 1,
            "ingestion_metadata": {
                "git_url": f"https://user:{SECRET}/x@host.test/o/r"
            },
        }
    )

    assert summary.git_url is None
    assert SECRET not in summary.model_dump_json()
