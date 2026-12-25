"""Spec 028 (#578) S0, A7: a node's symbol is derived from its stored path and
identity and verified by reconstruction, never read from the persisted column
(which the assembler leaves NULL) and never split on the first '#'."""

import pytest

from src.retrieval.codebase_queries import Node
from src.retrieval.product_graph import (
    Classified,
    NodeClass,
    Role,
    classify,
    default_visibility,
    derive_symbol_path,
)

pytestmark = pytest.mark.unit


def node(cid, path, doc_type="python source"):
    return Node(cid, path, doc_type=doc_type)


@pytest.mark.parametrize(
    "cid,path,expected",
    [
        ("pkg/a.py", "pkg/a.py", None),  # a file identity is its path
        ("pkg/a.py#A", "pkg/a.py", "A"),
        ("pkg/a.py#A.m", "pkg/a.py", "A.m"),
        ("pkg/a.py#import:os", "pkg/a.py", "import:os"),
        # a '#' inside the PATH: the stored path decides, not the first '#'
        ("docs/a#b.py#Foo.bar", "docs/a#b.py", "Foo.bar"),
        ("docs/a#b.py", "docs/a#b.py", None),
        # the identity function strips and normalises the stored path
        ("pkg/a.py#A", "pkg\\a.py", "A"),
        ("pkg/a.py#A", "/pkg/a.py/", "A"),
    ],
)
def test_derivation_recovers_the_symbol(cid, path, expected):
    assert derive_symbol_path(cid, path) == expected


@pytest.mark.parametrize(
    "cid,path",
    [
        ("other/b.py#A", "pkg/a.py"),  # identity under a different path
        ("pkg/a.py#", "pkg/a.py"),  # empty symbol
        ("pkg/a.py# A", "pkg/a.py"),  # a symbol that identity would have stripped
        ("pkg/a.pyx#A", "pkg/a.py"),  # prefix match without the separator
        ("EXTERNAL_SYMBOL:os.getcwd", ""),  # placeholders have no path
        ("pkg/a.py#A", ""),
    ],
)
def test_an_identity_that_cannot_be_reconstructed_is_refused(cid, path):
    assert derive_symbol_path(cid, path) is False


def test_the_naive_first_hash_split_would_be_wrong_here():
    cid = "docs/a#b.py#Foo.bar"
    assert cid.split("#", 1)[1] != "Foo.bar"
    assert derive_symbol_path(cid, "docs/a#b.py") == "Foo.bar"


@pytest.mark.parametrize(
    "n,expected,symbol",
    [
        (node("pkg/a.py", "pkg/a.py"), NodeClass.FILE, None),
        (node("pkg/a.py#A", "pkg/a.py"), NodeClass.CODE_SYMBOL, "A"),
        (
            node("web/app.ts#W.r", "web/app.ts", "typescript source"),
            NodeClass.CODE_SYMBOL,
            "W.r",
        ),
        (node("pkg/a.py#import:os", "pkg/a.py"), NodeClass.IMPORT_RECORD, "import:os"),
        (node("README.md", "README.md", "markdown_module"), NodeClass.OTHER, None),
        (
            node("README.md#title", "README.md", "markdown_section"),
            NodeClass.OTHER,
            None,
        ),
        (
            node("pyproject.toml", "pyproject.toml", "configuration"),
            NodeClass.OTHER,
            None,
        ),
        (node("x.py#f", "x.py", "unknown"), NodeClass.OTHER, None),
        (node("x.py#f", "x.py", None), NodeClass.OTHER, None),  # legacy node, no type
        (
            node("EXTERNAL_SYMBOL:a.b", "", "external"),
            NodeClass.PLACEHOLDER_SYMBOL,
            None,
        ),
        (
            node("EXTERNAL_MODULE:os", "", "external"),
            NodeClass.PLACEHOLDER_MODULE,
            None,
        ),
        (node("EXTERNAL_THING:x", "", "external"), NodeClass.OTHER, None),
        # a code type whose identity does not match its stored path fails closed
        (node("other.py#A", "pkg/a.py"), NodeClass.OTHER, None),
    ],
)
def test_classification_uses_stored_facts_only(n, expected, symbol):
    assert classify(n) == Classified(expected, symbol)


def test_a_node_whose_persisted_symbol_column_is_null_still_classifies():
    """Every node written by the current assembler has symbol_path NULL; the
    classifier never reads it (it is not even an attribute of Node)."""
    n = node("pkg/a.py#A.m", "pkg/a.py")
    assert not hasattr(n, "symbol_path")
    assert classify(n).symbol_path == "A.m"


def classified(kind, symbol=None):
    return Classified(kind, symbol)


@pytest.mark.parametrize(
    "kind,role,visible",
    [
        (NodeClass.CODE_SYMBOL, Role.ANCHOR, True),
        (NodeClass.FILE, Role.ANCHOR, True),
        (NodeClass.CODE_SYMBOL, Role.ENDPOINT, True),
        (NodeClass.IMPORT_RECORD, Role.ANCHOR, False),
        (NodeClass.IMPORT_RECORD, Role.ENDPOINT, True),
        (NodeClass.PLACEHOLDER_SYMBOL, Role.ANCHOR, False),
        (NodeClass.PLACEHOLDER_SYMBOL, Role.TARGET, True),
        (NodeClass.PLACEHOLDER_MODULE, Role.ANCHOR, False),
        (NodeClass.PLACEHOLDER_MODULE, Role.TARGET, True),
        (NodeClass.OTHER, Role.ANCHOR, False),
        (NodeClass.OTHER, Role.ENDPOINT, False),
        (NodeClass.OTHER, Role.TARGET, False),
    ],
)
def test_default_visibility(kind, role, visible):
    assert default_visibility(classified(kind), role) is visible
