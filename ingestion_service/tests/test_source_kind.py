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
        (None, "compose.yml", "unclassified"),
        (None, "Dockerfile", "unclassified"),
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
    ],
)
def test_evidence_basis(found, expected):
    assert kinds.evidence_basis(found) == expected
