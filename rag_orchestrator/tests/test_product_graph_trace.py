"""Spec 028 (#578) S3 (T040): the bounded trace over a synthetic graph.
Acceptance C1 to C5 (the pure layer) and the C4 differential against the legacy
traversal, which stays untouched."""

import random

import pytest

from src.retrieval import product_graph as pg
from src.retrieval import trace_impact
from src.retrieval.codebase_queries import CodebaseGraph, Node

pytestmark = pytest.mark.unit

A, B, C, D, E, F = (f"m.py#{n}" for n in "ABCDEF")
EXT = "EXTERNAL_SYMBOL:client.request"
EXT2 = "EXTERNAL_SYMBOL:other"
MOD = "EXTERNAL_MODULE:os"


def build(edges, meta=None, extra=(), doc_types=None):
    g = CodebaseGraph()
    ids = {c for e in edges for c in e[:2]} | set(extra)
    for cid in sorted(ids):
        if cid.startswith(("EXTERNAL_SYMBOL:", "EXTERNAL_MODULE:")):
            g.add_node(Node(cid, "", doc_type="external"))
        else:
            kind = (doc_types or {}).get(cid, "python source")
            g.add_node(Node(cid, cid.split("#", 1)[0], doc_type=kind))
    for f, t, rel in edges:
        g.add_edge(f, t, rel, (meta or {}).get((f, t, rel)))
    return g


def run(g, start, direction="outgoing", types=("CALL",), depth=2, nodes=12, gaps=50):
    info = pg.resolve_anchor(g, start)
    assert info is not None
    return pg.trace(g, info, direction, types, depth, nodes, gaps)


def shape(result):
    return [(h.depth, h.parent_id, h.node.canonical_id) for h in result.hops]


# --- C1: breadth first, deterministic order, first discovery ---------------------


def test_breadth_first_with_identity_order_at_equal_depth():
    g = build([(A, C, "CALL"), (A, B, "CALL"), (B, D, "CALL"), (C, E, "CALL")])
    assert shape(run(g, A, depth=3)) == [
        (1, A, B),
        (1, A, C),
        (2, B, D),
        (2, C, E),
    ]


def test_the_order_does_not_depend_on_how_the_edges_were_stored():
    edges = [(A, B, "CALL"), (A, C, "CALL"), (B, D, "CALL"), (C, D, "CALL")]
    reference = shape(run(build(edges), A, depth=3))
    rng = random.Random(7)
    for _ in range(20):
        shuffled = edges[:]
        rng.shuffle(shuffled)
        assert shape(run(build(shuffled), A, depth=3)) == reference


def test_a_node_is_attributed_to_the_first_edge_that_reaches_it():
    g = build([(A, B, "CALL"), (A, C, "CALL"), (B, D, "CALL"), (C, D, "CALL")])
    hops = {h.node.canonical_id: h for h in run(g, A, depth=3).hops}
    assert hops[D].parent_id == B  # not C: first discovery, identity order
    assert len(run(g, A, depth=3).hops) == 3  # D once, not once per path


def test_relation_types_are_taken_alphabetically_whatever_the_request_order():
    g = build([(A, B, "INHERITS"), (A, C, "CALL"), (A, D, "DEFINES")])
    one = run(g, A, types=("INHERITS", "CALL", "DEFINES"))
    two = run(g, A, types=("CALL", "DEFINES", "INHERITS"))
    assert shape(one) == shape(two) == [(1, A, C), (1, A, D), (1, A, B)]
    assert one.relation_types == ("CALL", "DEFINES", "INHERITS")


def test_a_cycle_and_a_self_loop_terminate_and_visit_each_node_once():
    g = build([(A, B, "CALL"), (B, A, "CALL"), (B, B, "CALL"), (B, C, "CALL")])
    result = run(g, A, depth=6)
    assert shape(result) == [(1, A, B), (2, B, C)]
    assert not result.truncated and not result.depth_limited


def test_incoming_walks_callers_and_keeps_the_stored_orientation():
    g = build([(B, A, "CALL"), (C, B, "CALL")])
    result = run(g, A, "incoming", depth=3)
    assert shape(result) == [(1, A, B), (2, B, C)]
    assert [(h.edge.from_id, h.edge.to_id) for h in result.hops] == [(B, A), (C, B)]


def test_the_start_is_never_a_hop():
    g = build([(A, B, "CALL"), (B, A, "CALL")])
    assert A not in {h.node.canonical_id for h in run(g, A, depth=4).hops}


# --- C2: depth_limited and truncated are independent and exact -------------------


def test_depth_limited_only_when_an_unexplored_edge_was_cut_off():
    g = build([(A, B, "CALL"), (B, C, "CALL")])
    cut = run(g, A, depth=1)
    assert cut.depth_limited and not cut.truncated
    whole = run(g, A, depth=2)
    assert not whole.depth_limited and not whole.truncated
    assert not run(g, A, depth=6).depth_limited


def test_a_back_edge_at_the_limit_is_not_an_unexplored_edge():
    g = build([(A, B, "CALL"), (B, A, "CALL")])
    assert not run(g, A, depth=1).depth_limited


def test_truncated_only_when_the_node_cap_kept_an_indexed_node_out():
    g = build([(A, B, "CALL"), (A, C, "CALL"), (A, D, "CALL")])
    capped = run(g, A, nodes=2)
    assert capped.truncated and len(capped.hops) == 2
    exact = run(g, A, nodes=3)
    assert (
        not exact.truncated and len(exact.hops) == 3
    )  # filling the cap is not truncation


def test_truncation_and_depth_limit_are_reported_together_when_both_happened():
    g = build([(A, B, "CALL"), (A, C, "CALL"), (B, D, "CALL"), (C, E, "CALL")])
    result = run(g, A, depth=1, nodes=1)
    assert result.truncated and result.depth_limited


def test_a_deeper_walk_never_loses_a_node_a_shallower_one_reached():
    rng = random.Random(3)
    ids = [f"m.py#n{i}" for i in range(12)]
    edges = list({(rng.choice(ids), rng.choice(ids), "CALL") for _ in range(30)})
    g = build(edges, extra=ids)
    previous: set[str] = set()
    for depth in range(1, 7):
        reached = {
            h.node.canonical_id for h in run(g, ids[0], depth=depth, nodes=30).hops
        }
        assert previous <= reached
        previous = reached


# --- C3: gaps are not nodes -------------------------------------------------------


def test_unresolved_names_are_gaps_outside_the_node_allowance_and_not_followed():
    g = build(
        [(A, EXT, "CALL"), (A, B, "CALL"), (EXT, C, "CALL")],
        meta={(A, EXT, "CALL"): {"call_sites": [7, 9], "count": 2}},
    )
    result = run(g, A, nodes=1)
    assert shape(result) == [(1, A, B)]
    assert not result.truncated  # the placeholder did not use the allowance
    [gap] = result.gaps
    assert (gap.parent_id, gap.relation_type, gap.reason) == (
        A,
        "CALL",
        "unresolved_name",
    )
    assert gap.symbolic_label == "client.request"
    assert gap.evidence == {
        "call_sites": [7, 9],
        "call_site_count": 2,
        "call_sites_truncated": False,
    }
    assert C not in {h.node.canonical_id for h in result.hops}  # never traversed


def test_an_unresolved_import_root_is_a_gap_with_its_own_reason():
    g = build([(A, MOD, "IMPORTS")])
    [gap] = run(g, A, types=("IMPORTS",)).gaps
    assert gap.reason == "unresolved_import_root" and gap.symbolic_label == "os"


def test_an_unresolved_name_at_the_depth_limit_counts_as_unexplored():
    g = build([(A, B, "CALL"), (B, EXT, "CALL")])
    assert run(g, A, depth=1).depth_limited


def test_the_gap_cap_is_reported_and_does_not_stop_the_walk():
    g = build([(A, EXT, "CALL"), (A, EXT2, "CALL"), (A, B, "CALL")])
    result = run(g, A, gaps=1)
    assert len(result.gaps) == 1 and result.gaps_truncated
    assert shape(result) == [(1, A, B)]
    assert not run(g, A, gaps=2).gaps_truncated


def test_gap_evidence_is_only_the_call_site_fields():
    g = build(
        [(A, EXT, "CALL")],
        meta={(A, EXT, "CALL"): {"call_sites": [3], "count": 1, "confidence": 0.0}},
    )
    assert set(run(g, A).gaps[0].evidence) == {
        "call_sites",
        "call_site_count",
        "call_sites_truncated",
    }


# --- visibility ------------------------------------------------------------------


def test_withheld_nodes_are_removed_whole_and_only_flagged():
    g = build(
        [(A, "README.md#s", "CALL"), (A, B, "CALL")],
        doc_types={"README.md#s": "markdown_section"},
    )
    result = run(g, A)
    assert shape(result) == [(1, A, B)] and result.limited_visibility
    assert not run(build([(A, B, "CALL")]), A).limited_visibility


# --- bounded work ------------------------------------------------------------------


def test_a_walk_over_too_many_edges_is_refused_not_shortened(monkeypatch):
    monkeypatch.setattr(pg, "MAX_TRACE_SCAN", 5)
    g = build(
        [(A, f"m.py#t{i}", "CALL") for i in range(4)]
        + [("m.py#t0", f"m.py#u{i}", "CALL") for i in range(4)]
    )
    with pytest.raises(pg.TooManyEdges):
        run(g, A, depth=3, nodes=30)


# --- C4: differential against the legacy traversal --------------------------------


def legacy(g, start, direction, depth, nodes, types):
    result = trace_impact.traced_path(
        g,
        start,
        set(types),
        "forward" if direction == "outgoing" else "reverse",
        depth,
        nodes,
    )
    return (
        [(h.hop_index, h.parent_canonical_id, h.canonical_id) for h in result.hops],
        result.truncated,
        result.depth_limited,
    )


@pytest.mark.parametrize("seed", range(40))
@pytest.mark.parametrize("direction", ["outgoing", "incoming"])
def test_the_new_walk_agrees_with_the_legacy_one_where_their_rules_overlap(
    seed, direction
):
    """Same graph with no placeholders and no withheld nodes, one relation type
    or types stored in alphabetical order: the same hops in the same order with
    the same parents, and the same truncated and depth_limited flags."""
    rng = random.Random(seed)
    ids = [f"m.py#n{i:02d}" for i in range(rng.randint(3, 14))]
    types = ("CALL", "INHERITS") if seed % 2 else ("CALL",)
    edges = {
        (rng.choice(ids), rng.choice(ids), rng.choice(types))
        for _ in range(rng.randint(2, 40))
    }
    # legacy iterates relation types in storage order: store alphabetically
    ordered = sorted(edges, key=lambda e: e[2])
    g = build(ordered, extra=ids)
    depth, nodes = rng.randint(1, 5), rng.randint(1, 15)
    start = ids[0]
    expected = legacy(g, start, direction, depth, nodes, types)
    result = run(g, start, direction, types, depth, nodes)
    assert (shape(result), result.truncated, result.depth_limited) == expected


def test_the_two_walks_differ_on_purpose_where_a_placeholder_is_involved():
    g = build([(A, EXT, "CALL"), (A, B, "CALL")])
    old_hops, _, _ = legacy(g, A, "outgoing", 2, 12, ("CALL",))
    assert EXT in {h[2] for h in old_hops}  # legacy: a placeholder is a hop
    assert EXT not in {h.node.canonical_id for h in run(g, A).hops}  # here: a gap


# --- evidence on hops -------------------------------------------------------------


def test_each_hop_carries_the_stored_evidence_of_the_edge_that_reached_it():
    g = build(
        [(A, B, "CALL")],
        meta={(A, B, "CALL"): {"call_sites": [4, 4], "count": 2, "confidence": 1.0}},
    )
    [hop] = run(g, A).hops
    assert hop.edge.evidence == {
        "call_sites": [4, 4],
        "call_site_count": 2,
        "call_sites_truncated": False,
        "confidence": 1.0,
    }
    assert (hop.edge.from_id, hop.edge.relation_type, hop.edge.to_id) == (A, "CALL", B)
    assert hop.node.path == "m.py" and hop.node.symbol_path == "B"
