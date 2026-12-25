"""Spec 028 (#578) S2 (T031): direct relationship enumeration over a synthetic
graph. Acceptance B1 to B8 and E3 (the predicate layer)."""

import random

import pytest

from src.retrieval import product_graph as pg
from src.retrieval.codebase_queries import CodebaseGraph, Node

pytestmark = pytest.mark.unit

A, B, C, D = "m.py#A", "m.py#B", "m.py#C", "m.py#D"


def build(edges, meta=None, extra=(), duplicates=None):
    """(from, to, type) triples in the order given; `meta` keyed by triple."""
    g = CodebaseGraph()
    ids = {c for e in edges for c in e[:2]} | set(extra)
    for cid in sorted(ids):
        if cid.startswith(("EXTERNAL_SYMBOL:", "EXTERNAL_MODULE:")):
            g.add_node(Node(cid, "", doc_type="external"))
        else:
            path = cid.split("#", 1)[0]
            g.add_node(Node(cid, path, doc_type="python source"))
    for f, t, rel in edges:
        g.add_edge(f, t, rel, (meta or {}).get((f, t, rel)))
    for triple, n in (duplicates or {}).items():
        g.duplicate_triples.add(triple)
        g.duplicate_counts[triple] = n
    return g


def enum(g, anchor, direction="outgoing", types=("CALL",)):
    info = pg.resolve_anchor(g, anchor)
    assert info is not None
    return pg.enumerate_relationships(g, info, direction, types)


def triples(rs):
    return [(k.from_id, k.relation_type, k.to_id) for k in rs.keys]


# --- B1: diamond keeps both inbound edges ---------------------------------------


def test_diamond_incoming_keeps_both_edges_and_both_outgoing_edges():
    g = build([(A, B, "CALL"), (A, C, "CALL"), (B, D, "CALL"), (C, D, "CALL")])
    assert triples(enum(g, D, "incoming")) == [(B, "CALL", D), (C, "CALL", D)]
    assert triples(enum(g, A, "outgoing")) == [(A, "CALL", B), (A, "CALL", C)]


# --- B2: two types between one pair ---------------------------------------------


def test_two_types_one_pair_are_two_records_ordered_by_type():
    g = build([(A, B, "INHERITS"), (A, B, "CALL")])
    rs = enum(g, A, types=("INHERITS", "CALL"))
    assert triples(rs) == [(A, "CALL", B), (A, "INHERITS", B)]


def test_the_default_selection_is_exactly_what_was_asked_for():
    g = build([(A, B, "INHERITS"), (A, B, "CALL"), (A, C, "DEFINES")])
    assert triples(enum(g, A, types=("CALL",))) == [(A, "CALL", B)]


def test_duplicate_types_in_the_selection_collapse():
    g = build([(A, B, "CALL")])
    assert enum(g, A, types=("CALL", "CALL")).count == 1


# --- B3: self-loop --------------------------------------------------------------


def test_a_self_loop_is_kept_in_both_directions():
    g = build([(A, A, "CALL")])
    assert triples(enum(g, A, "outgoing")) == [(A, "CALL", A)]
    assert triples(enum(g, A, "incoming")) == [(A, "CALL", A)]


# --- B5: orientation under incoming ---------------------------------------------


def test_incoming_keeps_the_stored_orientation():
    g = build([(B, A, "CALL")])
    rs = enum(g, A, "incoming")
    recs, _ = pg.describe_edges(g, rs.keys)
    assert (recs[0].from_id, recs[0].to_id) == (B, A)
    assert recs[0].target_resolution == pg.INDEXED_TARGET


# --- ordering independent of storage order --------------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_order_does_not_depend_on_the_stored_row_order(seed):
    edges = [
        (A, f"m.py#c{i:02d}", rel) for i in range(6) for rel in ("CALL", "DEFINES")
    ]
    edges += [(f"m.py#z{i}", A, "CALL") for i in range(4)]
    shuffled = edges[:]
    random.Random(seed).shuffle(shuffled)
    expect = triples(enum(build(edges), A, types=("CALL", "DEFINES")))
    assert triples(enum(build(shuffled), A, types=("CALL", "DEFINES"))) == expect
    inc = triples(enum(build(edges), A, "incoming"))
    assert triples(enum(build(shuffled), A, "incoming")) == inc


# --- B4: repeated sites and the cap ---------------------------------------------


def evidence_of(g, a, direction="outgoing", types=("CALL",)):
    rs = enum(g, a, direction, types)
    recs, notes = pg.describe_edges(g, rs.keys)
    return recs, notes


def test_repeated_sites_on_one_line_are_kept_in_order_with_the_exact_count():
    meta = {
        (A, B, "CALL"): {"call_sites": [28, 28, 29, 29], "count": 4, "confidence": 1.0}
    }
    recs, notes = evidence_of(build([(A, B, "CALL")], meta), A)
    assert recs[0].evidence == {
        "call_sites": [28, 28, 29, 29],
        "call_site_count": 4,
        "call_sites_truncated": False,
        "confidence": 1.0,
    }
    assert notes == set()


def test_the_site_cap_is_declared_flagged_and_the_count_stays_exact():
    sites = list(range(1, 201))
    meta = {(A, B, "CALL"): {"call_sites": sites, "count": 200, "confidence": 0.5}}
    recs, _ = evidence_of(build([(A, B, "CALL")], meta), A)
    ev = recs[0].evidence
    assert ev["call_sites"] == sites[: pg.EVIDENCE_LIST_CAP]
    assert (ev["call_site_count"], ev["call_sites_truncated"]) == (200, True)


def test_a_list_exactly_at_the_cap_is_not_truncated():
    sites = list(range(1, pg.EVIDENCE_LIST_CAP + 1))
    meta = {(A, B, "CALL"): {"call_sites": sites, "count": len(sites)}}
    recs, _ = evidence_of(build([(A, B, "CALL")], meta), A)
    assert recs[0].evidence["call_sites_truncated"] is False


def test_a_stored_count_that_disagrees_is_reported_and_not_trusted():
    meta = {(A, B, "CALL"): {"call_sites": [3, 4], "count": 9}}
    recs, notes = evidence_of(build([(A, B, "CALL")], meta), A)
    assert recs[0].evidence["call_site_count"] == 2
    assert notes == {pg.NOTE_COUNT_MISMATCH}


# --- B7: no synthesised zeros ---------------------------------------------------


def test_an_edge_with_no_metadata_has_no_evidence_fields():
    recs, notes = evidence_of(build([(A, B, "CALL")]), A)
    assert recs[0].evidence == {} and notes == set()


def test_a_stored_zero_confidence_is_kept_but_an_absent_one_is_never_invented():
    g = build(
        [(A, B, "CALL"), (A, C, "CALL")],
        {
            (A, B, "CALL"): {"confidence": 0.0, "call_sites": [1]},
            (A, C, "CALL"): {"call_sites": [2]},
        },
    )
    recs, _ = evidence_of(g, A)
    assert recs[0].evidence["confidence"] == 0.0
    assert "confidence" not in recs[1].evidence


@pytest.mark.parametrize(
    "meta",
    [
        {"call_sites": "12"},
        {"call_sites": [1, "2"]},
        {"call_sites": [0]},
        {"call_sites": [True]},
        {"call_sites": [1.5]},
        {"confidence": "high"},
        {"confidence": 7},
        {"confidence": True},
    ],
)
def test_malformed_evidence_is_dropped_and_reported_never_relayed(meta):
    recs, notes = evidence_of(build([(A, B, "CALL")], {(A, B, "CALL"): meta}), A)
    assert pg.NOTE_EVIDENCE_MALFORMED in notes
    assert recs[0].evidence == {}


# --- per-type allow-list (SC-003) -----------------------------------------------


def test_only_the_allow_listed_fields_of_each_type_are_returned():
    planted = {"secret": "x", "provenance": {"k": 1}, "snippet": "def f(): ..."}
    meta = {
        (A, B, "CALL"): {**planted, "call_sites": [1], "count": 1, "confidence": 1.0},
        (A, C, "IMPORTS"): {
            **planted,
            "imports": [["x", None], ["y", "z"]],
            "count": 2,
        },
        (A, D, "INHERITS"): {**planted, "bases": ["Base"], "confidence": 1.0},
        (B, C, "OVERRIDES"): {**planted, "method_name": "run"},
        (A, "m.py#E", "DEFINES"): {**planted, "confidence": 1.0},
    }
    g = build(
        [
            (A, B, "CALL"),
            (A, C, "IMPORTS"),
            (A, D, "INHERITS"),
            (B, C, "OVERRIDES"),
            (A, "m.py#E", "DEFINES"),
        ],
        meta,
    )
    keys = {
        t: evidence_of(g, a, types=(t,))[0][0].evidence
        for t, a in [
            ("CALL", A),
            ("IMPORTS", A),
            ("INHERITS", A),
            ("OVERRIDES", B),
            ("DEFINES", A),
        ]
    }
    assert keys["CALL"].keys() == {
        "call_sites",
        "call_site_count",
        "call_sites_truncated",
        "confidence",
    }
    assert keys["IMPORTS"] == {
        "imports": [{"name": "x", "alias": None}, {"name": "y", "alias": "z"}],
        "import_count": 2,
        "imports_truncated": False,
    }
    assert keys["INHERITS"] == {
        "bases": ["Base"],
        "base_count": 1,
        "bases_truncated": False,
        "confidence": 1.0,
    }
    assert keys["OVERRIDES"] == {"method_name": "run"}
    assert keys["DEFINES"] == {}


def test_long_import_and_base_lists_are_capped_with_exact_counts():
    pairs = [[f"n{i}", None] for i in range(100)]
    g = build(
        [(A, B, "IMPORTS"), (A, C, "INHERITS")],
        {
            (A, B, "IMPORTS"): {"imports": pairs},
            (A, C, "INHERITS"): {"bases": [f"b{i}" for i in range(70)]},
        },
    )
    imp = evidence_of(g, A, types=("IMPORTS",))[0][0].evidence
    assert (len(imp["imports"]), imp["import_count"], imp["imports_truncated"]) == (
        64,
        100,
        True,
    )
    inh = evidence_of(g, A, types=("INHERITS",))[0][0].evidence
    assert (len(inh["bases"]), inh["base_count"], inh["bases_truncated"]) == (
        64,
        70,
        True,
    )


# --- B6: resolution states ------------------------------------------------------


def test_resolution_comes_from_stored_facts_not_confidence_or_prefix_alone():
    ext = "EXTERNAL_SYMBOL:client.request"
    mod = "EXTERNAL_MODULE:requests"
    g = build(
        [(A, B, "CALL"), (A, ext, "CALL"), ("m.py", mod, "IMPORTS")],
        {
            (A, B, "CALL"): {"confidence": 0.0, "call_sites": [1]},
            (A, ext, "CALL"): {"confidence": 1.0, "call_sites": [2]},
        },
        extra=("m.py",),
    )
    recs, _ = evidence_of(g, A)
    by_to = {r.to_id: r for r in recs}
    assert by_to[B].target_resolution == pg.INDEXED_TARGET
    assert by_to[B].symbolic_label is None and by_to[B].to_path == "m.py"
    assert by_to[ext].target_resolution == pg.UNRESOLVED_NAME
    assert by_to[ext].symbolic_label == "client.request" and by_to[ext].to_path is None
    imp, _ = evidence_of(g, "m.py", types=("IMPORTS",))
    assert imp[0].target_resolution == pg.UNRESOLVED_IMPORT_ROOT
    assert imp[0].symbolic_label == "requests"


def test_a_node_that_only_spells_a_placeholder_is_not_one():
    # Same prefix but a code document type: the stored fact decides, not the spelling.
    g = CodebaseGraph()
    g.add_node(Node(A, "m.py", doc_type="python source"))
    g.add_node(Node("EXTERNAL_SYMBOL:x", "x.py", doc_type="python source"))
    g.add_edge(A, "EXTERNAL_SYMBOL:x", "CALL")
    rs = enum(g, A)
    # `derive_symbol_path` cannot reconstruct that identity under its path, so it is
    # outside the visible class and the edge is withheld whole.
    assert rs.count == 0 and rs.limited_visibility is True


# --- B8: duplicate stored triples -----------------------------------------------


def test_a_duplicated_stored_triple_is_reported_with_its_count():
    g = build([(A, B, "CALL"), (A, C, "CALL")], duplicates={(A, B, "CALL"): 3})
    recs, notes = evidence_of(g, A)
    assert [(r.to_id, r.stored_record_count) for r in recs] == [(B, 3), (C, 1)]
    assert notes == {pg.NOTE_DUPLICATE_RECORDS}
    assert enum(g, A).count == 2  # one record per triple, never three


# --- E3: whole-edge removal for withheld endpoints ------------------------------


def withheld_world():
    g = build([(A, B, "CALL"), (A, "README.md#sec", "CALL"), ("cfg.toml#k", A, "CALL")])
    g.nodes["README.md#sec"].doc_type = "markdown_section"
    g.nodes["cfg.toml#k"].doc_type = "configuration"
    g.edge_metadata[(A, "README.md#sec", "CALL")] = {
        "call_sites": [9],
        "confidence": 1.0,
    }
    return g


def test_an_edge_with_a_withheld_endpoint_is_removed_whole_before_counting():
    g = withheld_world()
    out, inc = enum(g, A, "outgoing"), enum(g, A, "incoming")
    assert triples(out) == [(A, "CALL", B)] and out.limited_visibility is True
    assert triples(inc) == [] and inc.count == 0 and inc.limited_visibility is True


def test_a_selection_that_touches_no_withheld_node_reports_no_limit():
    g = withheld_world()
    assert enum(g, B, "incoming").limited_visibility is False


def test_a_replaced_visibility_predicate_takes_effect_for_endpoints_and_anchors(
    monkeypatch,
):
    g = build([(A, B, "CALL"), (A, C, "CALL")])
    monkeypatch.setattr(
        pg,
        "VISIBILITY",
        lambda classified, role: not (classified.symbol_path or "").startswith("B"),
    )
    rs = enum(g, A)
    assert triples(rs) == [(A, "CALL", C)] and rs.limited_visibility is True
    assert pg.resolve_anchor(g, B) is None


# --- E3a: absent, placeholder, import, Markdown, configuration, withheld --------


@pytest.mark.parametrize(
    "cid",
    [
        "m.py#absent",
        "EXTERNAL_SYMBOL:f",
        "EXTERNAL_MODULE:os",
        "m.py#import:os",
        "README.md#sec",
        "cfg.toml#k",
        "m.py#odd",
    ],
)
def test_every_non_anchor_is_the_same_answer_as_an_absent_node(cid):
    g = build(
        [(A, B, "CALL")],
        extra=("m.py#import:os", "EXTERNAL_SYMBOL:f", "EXTERNAL_MODULE:os"),
    )
    g.add_node(Node("README.md#sec", "README.md", doc_type="markdown_section"))
    g.add_node(Node("cfg.toml#k", "cfg.toml", doc_type="configuration"))
    g.add_node(Node("m.py#odd", "other.py", doc_type="python source"))
    assert pg.resolve_anchor(g, cid) is None


def test_file_nodes_and_symbols_are_anchors_and_report_their_names():
    g = build([("m.py", A, "DEFINES")], extra=("m.py",))
    file_anchor, symbol_anchor = pg.resolve_anchor(g, "m.py"), pg.resolve_anchor(g, A)
    assert (file_anchor.path, file_anchor.symbol_path) == ("m.py", None)
    assert (symbol_anchor.path, symbol_anchor.symbol_path) == ("m.py", "A")


# --- paging: keyset, exact total, smaller pages --------------------------------


def test_paging_resumes_from_a_stable_key_and_never_skips_or_repeats():
    edges = [(A, f"m.py#c{i:02d}", "CALL") for i in range(23)]
    rs = enum(build(edges), A)
    seen, after = [], None
    for _ in range(50):  # bounded: a broken order must fail, not hang
        page = rs.page(after, 5)
        if not page:
            break
        seen += page
        after = page[-1]
    assert seen == rs.keys and rs.count == 23


def test_a_smaller_page_after_a_larger_one_continues_at_the_same_place():
    rs = enum(build([(A, f"m.py#c{i:02d}", "CALL") for i in range(12)]), A)
    first = rs.page(None, 10)
    assert rs.page(first[3], 4) == rs.keys[4:8]


# --- bounded scan (FR-063) ------------------------------------------------------


def test_a_hub_over_the_scan_bound_is_a_limit_not_a_short_list(monkeypatch):
    monkeypatch.setattr(pg, "MAX_EDGE_SCAN", 5)
    g = build([(A, f"m.py#c{i}", "CALL") for i in range(6)])
    with pytest.raises(pg.TooManyEdges) as excinfo:
        enum(g, A)
    assert excinfo.value.measured == 6


def test_the_scan_bound_counts_only_the_selected_types(monkeypatch):
    monkeypatch.setattr(pg, "MAX_EDGE_SCAN", 5)
    g = build([(A, f"m.py#c{i}", "DEFINES") for i in range(6)] + [(A, B, "CALL")])
    assert enum(g, A, types=("CALL",)).count == 1


def test_the_measured_figure_never_counts_a_withheld_edge(monkeypatch):
    monkeypatch.setattr(pg, "MAX_EDGE_SCAN", 2)
    g = build(
        [(A, f"m.py#c{i}", "CALL") for i in range(3)] + [("README.md#s", A, "CALL")]
    )
    g.nodes["README.md#s"].doc_type = "markdown_section"
    with pytest.raises(pg.TooManyEdges) as excinfo:
        enum(g, A, "outgoing")
    assert excinfo.value.measured == 3
    g2 = build(
        [(A, f"m.py#c{i}", "CALL") for i in range(2)] + [("README.md#s", A, "CALL")]
    )
    g2.nodes["README.md#s"].doc_type = "markdown_section"
    assert enum(g2, A, "incoming").count == 0  # the only incoming edge is withheld


# --- review finding 4: stored evidence is bounded work, not a scan --------------


class CountingList(list):
    """Records every item touched by iteration or single-item access."""

    touched = 0

    def __iter__(self):
        for item in super().__iter__():
            CountingList.touched += 1
            yield item

    def __getitem__(self, index):
        if not isinstance(index, slice):
            CountingList.touched += 1
        return super().__getitem__(index)


def test_validation_work_is_bounded_by_the_cap_not_by_the_stored_list():
    huge = 200_000
    sites = CountingList(range(1, huge + 1))
    sites[-1] = "garbage"  # past the cap: never returned, never examined
    CountingList.touched = 0
    g = build([(A, B, "CALL")], {(A, B, "CALL"): {"call_sites": sites, "count": huge}})
    recs, notes = pg.describe_edges(g, enum(g, A).keys)
    assert CountingList.touched == 0  # only a slice of the cap is read
    ev = recs[0].evidence
    assert ev["call_site_count"] == huge and len(ev["call_sites"]) == 64
    assert ev["call_sites_truncated"] is True and notes == set()


def test_imports_and_bases_are_bounded_the_same_way():
    pairs = CountingList([f"n{i}", None] for i in range(100_000))
    bases = CountingList(f"B{i}" for i in range(100_000))
    g = build(
        [(A, B, "IMPORTS"), (A, C, "INHERITS")],
        {(A, B, "IMPORTS"): {"imports": pairs}, (A, C, "INHERITS"): {"bases": bases}},
    )
    CountingList.touched = 0
    recs, _ = pg.describe_edges(g, enum(g, A, types=("IMPORTS", "INHERITS")).keys)
    assert CountingList.touched == 0
    assert {r.relation_type: len(next(iter(r.evidence.values()))) for r in recs} == {
        "IMPORTS": 64,
        "INHERITS": 64,
    }


def test_the_returned_prefix_is_still_validated():
    g = build(
        [(A, B, "CALL")], {(A, B, "CALL"): {"call_sites": [1, "x", 3], "count": 3}}
    )
    recs, notes = pg.describe_edges(g, enum(g, A).keys)
    assert recs[0].evidence == {} and notes == {pg.NOTE_EVIDENCE_MALFORMED}


@pytest.mark.parametrize(
    "meta,rel",
    [
        ({"imports": [["", None]]}, "IMPORTS"),
        ({"imports": [["a", ""]]}, "IMPORTS"),
        ({"bases": [""]}, "INHERITS"),
        ({"method_name": ""}, "OVERRIDES"),
    ],
)
def test_empty_names_are_malformed_not_relayed(meta, rel):
    g = build([(A, B, rel)], {(A, B, rel): meta})
    recs, notes = pg.describe_edges(g, enum(g, A, types=(rel,)).keys)
    assert recs[0].evidence == {} and pg.NOTE_EVIDENCE_MALFORMED in notes


# --- review finding 1: a file called EXTERNAL_* is not a placeholder ------------


def test_a_code_file_named_external_is_an_ordinary_node():
    caller, callee = "EXTERNAL_tools.py#run", "EXTERNAL_SYMBOL.py#go"
    g = build([(caller, A, "CALL"), (A, callee, "CALL")])
    assert pg.resolve_anchor(g, caller) is not None
    recs, _ = pg.describe_edges(g, enum(g, A, "outgoing").keys)
    assert (recs[0].target_resolution, recs[0].to_path) == (
        pg.INDEXED_TARGET,
        "EXTERNAL_SYMBOL.py",
    )
    recs, _ = pg.describe_edges(g, enum(g, A, "incoming").keys)
    assert (recs[0].from_path, recs[0].from_id) == ("EXTERNAL_tools.py", caller)
