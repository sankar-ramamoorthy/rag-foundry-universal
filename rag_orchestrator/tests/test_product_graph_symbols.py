"""Spec 028 (#578) S1 (T021): exact symbol search over a synthetic graph.
Acceptance A1 to A4 and A7."""

import pytest

from src.retrieval import product_graph as pg
from src.retrieval.codebase_queries import CodebaseGraph, Node

pytestmark = pytest.mark.unit


def graph_of(*nodes):
    g = CodebaseGraph()
    for n in nodes:
        g.add_node(n)
    return g


def code(cid, path, start=None, end=None, doc_type="python source"):
    return Node(cid, path, doc_type=doc_type, start_line=start, end_line=end)


def fixture():
    return graph_of(
        code("a.py", "a.py"),  # a file: never a match
        code("a.py#get", "a.py", 3, 5),
        code("a.py#Client", "a.py", 8, 40),
        code("a.py#Client.get", "a.py", 10, 20),
        code("b.py#Client.get", "b.py", 4, 9),
        code("b.py#Session.get", "b.py", 12, 15),
        code("docs/a#b.py#Foo.bar", "docs/a#b.py", 2, 3),  # '#' in the path
        code("a.py#import:get", "a.py"),  # import record spelled like a symbol
        code("README.md#get", "README.md", doc_type="markdown_section"),
        code("cfg.toml#get", "cfg.toml", doc_type="configuration"),
        Node("EXTERNAL_SYMBOL:get", "", doc_type="external"),
        Node("c.py#odd", "elsewhere.py", doc_type="python source"),  # unreconstructible
        Node("legacy.py#old", "legacy.py"),  # a legacy node with no document type
    )


def index():
    return pg.build_symbol_index(fixture())


def ids(matches):
    return [e.canonical_id for e in matches.entries]


def test_a_bare_name_matches_every_symbol_with_that_last_component():
    m = pg.search_symbols(index(), "get")
    assert ids(m) == [
        "a.py#Client.get",
        "a.py#get",
        "b.py#Client.get",
        "b.py#Session.get",
    ]
    assert (m.count, m.resolution) == (4, "ambiguous")


def test_a_qualified_name_matches_that_graph_path_only():
    m = pg.search_symbols(index(), "Client.get")
    assert ids(m) == ["a.py#Client.get", "b.py#Client.get"]


def test_an_exact_canonical_identity_is_a_direct_lookup():
    m = pg.search_symbols(index(), "b.py#Client.get")
    assert ids(m) == ["b.py#Client.get"] and m.resolution == "unique"
    assert m.entries[0].symbol_path == "Client.get" and m.entries[0].path == "b.py"


def test_a_path_filter_narrows_to_one_file_exactly():
    m = pg.search_symbols(index(), "get", path="b.py")
    assert ids(m) == ["b.py#Client.get", "b.py#Session.get"]
    assert pg.search_symbols(index(), "get", path="B.py").resolution == "none"
    assert pg.search_symbols(index(), "get", path="b").resolution == "none"


def test_matching_is_exact_and_case_sensitive():
    for query in ("GET", "Get", "ge", "get ", "Client.GET", "*", "Client."):
        assert pg.search_symbols(index(), query).resolution == "none", query


def test_non_code_spellings_are_never_matches():
    """A3: an import record, a Markdown section, a configuration key and a
    placeholder spelled `get` are not symbols; neither is a bare file."""
    m = pg.search_symbols(index(), "get")
    assert not any(
        c in ids(m)
        for c in (
            "a.py#import:get",
            "README.md#get",
            "cfg.toml#get",
            "EXTERNAL_SYMBOL:get",
        )
    )
    assert pg.search_symbols(index(), "a.py").resolution == "none"  # the file node
    assert pg.search_symbols(index(), "import:get").resolution == "none"
    assert pg.search_symbols(index(), "EXTERNAL_SYMBOL:get").resolution == "none"


def test_a_hash_in_the_stored_path_is_split_by_the_stored_path():
    """A4."""
    m = pg.search_symbols(index(), "Foo.bar")
    assert ids(m) == ["docs/a#b.py#Foo.bar"]
    assert m.entries[0].path == "docs/a#b.py" and m.entries[0].symbol_path == "Foo.bar"
    assert pg.search_symbols(index(), "b.py#Foo.bar").resolution == "none"


def test_a_symbol_path_null_everywhere_is_not_needed_and_odd_identities_are_withheld():
    """A7: the fixture nodes carry no symbol_path at all (as every persisted
    node today). A node whose identity does not reconstruct from its stored path,
    and a node with no document type, are not matches."""
    assert pg.search_symbols(index(), "odd").resolution == "none"
    assert pg.search_symbols(index(), "old").resolution == "none"
    assert pg.search_symbols(index(), "c.py#odd").resolution == "none"


def test_the_whole_set_is_counted_independent_of_the_page_size():
    """A1: limit 1 still reports ambiguous with the exact count."""
    m = pg.search_symbols(index(), "get")
    first = m.page(None, 1)
    assert [e.canonical_id for e in first] == ["a.py#Client.get"]
    assert m.count == 4 and m.resolution == "ambiguous"


def test_paging_resumes_from_a_key_not_an_offset_and_may_change_size():
    m = pg.search_symbols(index(), "get")
    seen, after = [], None
    for size in (1, 2, 1, 5):
        page = m.page(after, size)
        if not page:
            break
        seen += [e.canonical_id for e in page]
        after = page[-1].canonical_id
    assert seen == ids(m)  # no duplicate, no omission
    assert m.page("b.py#Session.get", 5) == []  # past the end
    assert [e.canonical_id for e in m.page("a.py#Client.get", 1)] == ["a.py#get"]


def test_a_key_that_is_not_in_the_set_still_resumes_after_it():
    m = pg.search_symbols(index(), "get")
    assert [e.canonical_id for e in m.page("a.py#h", 5)] == [
        "b.py#Client.get",
        "b.py#Session.get",
    ]


def test_ordering_is_by_canonical_identity_not_insertion_order():
    g = graph_of(code("z.py#f", "z.py"), code("a.py#f", "a.py"), code("m.py#f", "m.py"))
    assert ids(pg.search_symbols(pg.build_symbol_index(g), "f")) == [
        "a.py#f",
        "m.py#f",
        "z.py#f",
    ]


def test_overloads_are_one_node_so_one_candidate():
    """A2: same-name definitions collapse into one node; the search reports one
    candidate and leaves the multiplicity to the location check."""
    g = graph_of(code("p.py#A.m", "p.py", 9, 10))
    assert pg.search_symbols(pg.build_symbol_index(g), "A.m").resolution == "unique"


def test_nested_methods_are_found_under_their_stored_name():
    g = graph_of(
        code("p.py#Outer.Inner", "p.py"),
        code("p.py#Inner.deep", "p.py"),
    )
    idx = pg.build_symbol_index(g)
    assert pg.search_symbols(idx, "deep").resolution == "unique"
    assert pg.search_symbols(idx, "Inner.deep").resolution == "unique"
    assert pg.search_symbols(idx, "Outer.Inner.deep").resolution == "none"


def test_an_oversized_match_set_is_a_limit_not_a_truncated_list(monkeypatch):
    monkeypatch.setattr(pg, "MAX_MATCHES", 3)
    g = graph_of(*[code(f"f{i}.py#dup", f"f{i}.py") for i in range(4)])
    idx = pg.build_symbol_index(g)
    with pytest.raises(pg.TooManyMatches) as raised:
        pg.search_symbols(idx, "dup")
    assert raised.value.measured == 4
    assert pg.search_symbols(idx, "dup", path="f1.py").resolution == "unique"


def test_visibility_is_one_replaceable_predicate(monkeypatch):
    """A symbol the predicate withholds is neither indexed nor matched; the
    swap takes effect without touching the search."""
    monkeypatch.setattr(
        pg,
        "VISIBILITY",
        lambda classified, role: classified.symbol_path != "Client.get",
    )
    m = pg.search_symbols(pg.build_symbol_index(fixture()), "get")
    assert ids(m) == ["a.py#get", "b.py#Session.get"]


def test_the_index_is_built_once_per_graph():
    g = fixture()
    first = pg.ensure_symbol_index(g)
    assert pg.ensure_symbol_index(g) is first
