import pytest

from foundry_mcp.errors import ToolFailure
from foundry_mcp.validation import (
    MAX_CURSOR_CHARS,
    require_glob,
    require_limit,
    require_lines,
    require_path,
    require_uuid,
    sha256_text,
    unwrap_cursor,
    wrap_cursor,
)
from fake_foundry import GEN_ID, REPO_ID

pytestmark = pytest.mark.unit


def code(exc):
    return exc.value.payload["code"]


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "C:/x",
        "c:x",
        "a/../b",
        "./a",
        "a\\b",
        "a\x00b",
        "",
        "a//b",
        "a/",
        "..",
    ],
)
def test_bad_paths_refused(path):
    with pytest.raises(ToolFailure) as exc:
        require_path(path)
    assert code(exc) == "invalid_request"


def test_good_path_keeps_case():
    assert require_path("Pkg/Mod.PY") == "Pkg/Mod.PY"


@pytest.mark.parametrize("glob", ["/abs", "a/../b", "a\\b", "", "x" * 600])
def test_bad_globs_refused(glob):
    with pytest.raises(ToolFailure):
        require_glob(glob)


def test_recursive_glob_accepted():
    assert require_glob("httpx/**/*.py") == "httpx/**/*.py"


@pytest.mark.parametrize("value", [0, 51, -1, True, "5", 1.5])
def test_limit_bounds(value):
    with pytest.raises(ToolFailure):
        require_limit(value, 20, 50)


def test_limit_default_and_max():
    assert require_limit(None, 20, 50) == 20
    assert require_limit(50, 20, 50) == 50


def test_lines_defaults_and_bounds():
    assert require_lines(None, None) == (1, 80)
    assert require_lines(494, None) == (494, 573)
    assert require_lines(10, 209) == (10, 209)
    for bad in [(0, 5), (5, 4), (1, 201), (True, 5), (1, True), ("1", 5)]:
        with pytest.raises(ToolFailure):
            require_lines(*bad)


def test_uuid_canonicalised_and_refused():
    assert require_uuid(REPO_ID.upper(), "repo_id") == REPO_ID
    with pytest.raises(ToolFailure):
        require_uuid("nope", "repo_id")
    with pytest.raises(ToolFailure):
        require_uuid(None, "repo_id")


def test_cursor_roundtrip_and_binding():
    f = {"glob": "a/**"}
    tok = wrap_cursor("find_files", REPO_ID, GEN_ID, f, "b184MjA")
    assert unwrap_cursor(tok, "find_files", REPO_ID, GEN_ID, f) == "b184MjA"
    assert wrap_cursor("find_files", REPO_ID, GEN_ID, f, None) is None
    assert unwrap_cursor(None, "find_files", REPO_ID, GEN_ID, f) is None
    for args in [
        ("list_declarations", REPO_ID, GEN_ID, f),
        ("find_files", "5" * 8 + REPO_ID[8:], GEN_ID, f),
        ("find_files", REPO_ID, "5" * 8 + GEN_ID[8:], f),
        ("find_files", REPO_ID, GEN_ID, {"glob": "other"}),
    ]:
        with pytest.raises(ToolFailure):
            unwrap_cursor(tok, *args)


def test_long_upstream_cursor_survives_wrapping():
    """Regression (review of PR #574): a valid 3,306-character upstream cursor was
    wrapped into a 4,588-character token that the adapter then refused."""
    upstream = "A" * 3306
    f = {"glob": "**/*"}
    token = wrap_cursor("find_files", REPO_ID, GEN_ID, f, upstream)
    assert token is not None
    assert unwrap_cursor(token, "find_files", REPO_ID, GEN_ID, f) == upstream


@pytest.mark.parametrize(
    "tool,filters",
    [
        ("find_files", {"glob": "界" * 512}),
        ("list_declarations", {"path": "\U0001f600" * 1024}),
        ("list_declarations", {"path": 'q"' * 512}),
    ],
)
def test_every_issued_continuation_is_consumable_at_the_largest_sizes(tool, filters):
    """The largest upstream cursor Foundry issues (4,096) with the largest filters the
    adapter accepts: the token is issued and consumed, or it is never issued."""
    upstream = "Zm9v" * 1024  # 4,096 characters
    token = wrap_cursor(tool, REPO_ID, GEN_ID, filters, upstream)
    assert token is not None and len(token) <= MAX_CURSOR_CHARS
    assert unwrap_cursor(token, tool, REPO_ID, GEN_ID, filters) == upstream


def test_token_size_does_not_depend_on_the_filters():
    small = wrap_cursor("find_files", REPO_ID, GEN_ID, {"glob": "a"}, "AAAA")
    large = wrap_cursor("find_files", REPO_ID, GEN_ID, {"glob": "界" * 512}, "AAAA")
    assert small is not None and large is not None and len(small) == len(large)


@pytest.mark.parametrize("upstream", ["A" * 4097, "", 5, "has space", 'q"uote', "é"])
def test_an_upstream_cursor_the_adapter_could_not_consume_is_never_issued(upstream):
    with pytest.raises(ToolFailure) as exc:
        wrap_cursor("find_files", REPO_ID, GEN_ID, {"glob": "a"}, upstream)
    assert code(exc) == "invalid_upstream"


@pytest.mark.parametrize("junk", ["!!!", "e30", "x" * 5000, 5])
def test_garbage_cursor_refused(junk):
    with pytest.raises(ToolFailure):
        unwrap_cursor(junk, "find_files", REPO_ID, GEN_ID, {})


def test_digest_is_utf8_sha256():
    # sha256 of the two UTF-8 bytes c3 a9, not of a latin-1 or escaped form
    assert (
        sha256_text("\u00e9")
        == "4a99557e4033c3539de2eb65472017cad5f9557f7a0625a09f1c3f6e2ba69c4c"
    )


def test_require_query_is_opaque_text_without_control_characters():
    from foundry_mcp.validation import require_query

    assert require_query("Client.get") == "Client.get"
    assert require_query("a/b#c.py#X.y") == "a/b#c.py#X.y"
    for bad in ("", None, 5, "a\nb", "a\x00b", "a\x7fb", "x" * 1601):
        with pytest.raises(ToolFailure):
            require_query(bad)
