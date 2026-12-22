"""Spec 024 (#430): source kind and evidence basis."""

import pytest

from shared import source_kind as kinds
from src.core.codebase.repo_graph_builder import EXTRACTORS
from src.core.source_navigation import SOURCE_TYPES

pytestmark = pytest.mark.unit


def test_classifier_covers_exactly_the_extractor_suffixes():
    # A new extractor must say whether its files are code or documentation.
    assert kinds.CODE_SUFFIXES | kinds.DOCUMENTATION_SUFFIXES == set(EXTRACTORS)
    assert not kinds.CODE_SUFFIXES & kinds.DOCUMENTATION_SUFFIXES


@pytest.mark.parametrize(
    "path",
    [
        ".env", "a/.env.production", "prod.env", "certs/server.pem", "tls.key",
        "store.p12", "app.keystore", "id_rsa", "keys/id_ed25519",
        "config/secrets.yml", "aws-credentials.json", "secrets/prod.yaml",
        "deploy/credentials/values.yml",
    ],
)
def test_names_that_are_never_opened(path):
    assert kinds.is_secret_file_name(path)


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml", "docker-compose.yml", "crates/secrets/Cargo.toml",
        "src/secrets.py", "docs/secrets.md", "environment.yml", "keys.yaml",
    ],
)
def test_names_that_are_screened_rather_than_refused(path):
    assert not kinds.is_secret_file_name(path)


def test_configuration_names_never_include_code_or_documentation():
    assert kinds.is_configuration_path("svc/dockerfile")
    assert kinds.is_configuration_path("DOCKERFILE.dev")
    assert kinds.is_configuration_path("Requirements-dev.TXT")
    assert not kinds.is_configuration_path("Dockerfile.py")
    assert not kinds.is_configuration_path("Dockerfile.md")


def test_code_doc_types_match_the_source_reader():
    assert kinds.CODE_DOC_TYPES == SOURCE_TYPES


@pytest.mark.parametrize(
    "doc_type,path,expected",
    [
        ("python source", "a.py", "code"),
        ("markdown_module", "README.md", "documentation"),
        ("markdown_section", "docs/a.md", "documentation"),
        # The indexed type wins over the suffix.
        ("markdown_module", "report.pdf", "documentation"),
        ("manifest", "pyproject.toml", "unclassified"),
        ("file", "a.py", "unclassified"),
        (None, "src/app.tsx", "code"),
        (None, "docs/README.md", "documentation"),
        # Spec 025 (#547): configuration, by stored type or by allowed name.
        ("configuration", "pyproject.toml", "configuration"),
        (None, "compose.yml", "configuration"),
        (None, "svc/Dockerfile", "configuration"),
        (None, "Dockerfile.dev", "configuration"),
        (None, "requirements-dev.txt", "configuration"),
        (None, "notes.txt", "unclassified"),
        (None, ".env", "unclassified"),
        (None, ".md", "unclassified"),
        (None, "dir.py/notes", "unclassified"),
        (None, None, "unclassified"),
    ],
)
def test_source_kind(doc_type, path, expected):
    assert kinds.source_kind(doc_type, path) == expected


@pytest.mark.parametrize(
    "found,expected",
    [
        ([], "unknown"),
        (["code"], "code"),
        (["documentation", "documentation"], "documentation_only"),
        (["code", "documentation"], "code_and_documentation"),
        (["code", "unclassified"], "code"),
        (["documentation", "unclassified"], "unknown"),
        (["unclassified"], "unknown"),
        (["configuration"], "configuration_only"),
        (["configuration", "documentation"], "documentation_and_configuration"),
        (["code", "configuration"], "code_and_configuration"),
        (
            ["code", "configuration", "documentation"],
            "code_documentation_and_configuration",
        ),
        (["configuration", "unclassified"], "unknown"),
    ],
)
def test_evidence_basis(found, expected):
    assert kinds.evidence_basis(found) == expected
