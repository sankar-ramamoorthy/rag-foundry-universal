# rag_orchestrator/tests/test_trace_edge_characterization.py
"""
Issue #572 (spec 028, MCP-2, Phase 6 A): CHARACTERIZATION ONLY.

These tests record what the current `traced_path` (and the stored graph it walks)
does with edges. They assert today's behaviour, not a wish. Nothing here changes
the traversal, `coverage` semantics, an API contract or extraction; a difference
worth fixing is a separate issue. The note that interprets them is
`DOCS/test_results/2026-12-23-572-trace-edge-characterization.md`.

What the persistence layer keeps (one record per (from, to, type), repeated call
sites in one list, same-named definitions collapsed) is pinned on the ingestion
side by `ingestion_service/tests/api/test_symbol_persistence_characterization.py`
(spec 028 T001) and is not repeated here.
"""

import pytest

from src.retrieval.codebase_queries import CodebaseGraph, Node
from src.retrieval.trace_impact import traced_path

pytestmark = pytest.mark.unit


def _graph(edges, metadata=None) -> CodebaseGraph:
    """(from, to, type) triples in the given order; metadata keyed by triple."""
    graph = CodebaseGraph()
    for cid in {c for e in edges for c in e[:2]}:
        graph.add_node(Node(canonical_id=cid, file_path=cid.split("#", 1)[0]))
    for from_cid, to_cid, rel in edges:
        graph.add_edge(
            from_cid, to_cid, rel, (metadata or {}).get((from_cid, to_cid, rel))
        )
    return graph


def _adjacency(graph, cid, direction, rel):
    """Every stored edge around `cid`: what direct enumeration would list."""
    node = graph.get_node(cid)
    table = node.out_edges if direction == "outgoing" else node.in_edges
    return sorted(n.canonical_id for n in table.get(rel, ()))


A, B, C, D = "m.py#A", "m.py#B", "m.py#C", "m.py#D"


def _trace(graph, start, rel=("CALL",), direction="forward", depth=3, nodes=50):
    return traced_path(graph, start, set(rel), direction, depth, nodes)


# --- Diamond: alternative paths and both inbound edges ----------------------


def test_diamond_trace_keeps_one_inbound_edge_to_d_adjacency_keeps_both():
    graph = _graph([(A, B, "CALL"), (A, C, "CALL"), (B, D, "CALL"), (C, D, "CALL")])
    result = _trace(graph, A)
    by_node = {h.canonical_id: h for h in result.hops}
    assert sorted(by_node) == [B, C, D]
    # D is attributed to the first edge that reached it (B before C); C -> D is
    # not in the result at all: a first-discovery tree, not the set of edges.
    assert by_node[D].parent_canonical_id == B
    assert len(result.hops) == 3
    # The graph still holds both edges, so direct adjacency can report them.
    assert _adjacency(graph, D, "incoming", "CALL") == [B, C]


def test_diamond_incoming_trace_from_d_reaches_b_and_c_then_a_once():
    graph = _graph([(A, B, "CALL"), (A, C, "CALL"), (B, D, "CALL"), (C, D, "CALL")])
    result = _trace(graph, D, direction="reverse")
    by_node = {h.canonical_id: h for h in result.hops}
    assert sorted(by_node) == [A, B, C]
    assert by_node[A].parent_canonical_id == B  # the C -> A branch is dropped
    assert _adjacency(graph, A, "outgoing", "CALL") == [B, C]


# --- Two relation types between one pair ------------------------------------


def test_two_types_one_pair_survive_in_the_graph_but_trace_records_one():
    both = [(A, B, "CALL"), (A, B, "INHERITS")]
    graph = _graph(both)
    result = _trace(graph, A, rel=("CALL", "INHERITS"))
    assert [h.canonical_id for h in result.hops] == [B]  # one hop for two edges
    assert _adjacency(graph, A, "outgoing", "CALL") == [B]
    assert _adjacency(graph, A, "outgoing", "INHERITS") == [B]


def test_the_attributed_type_follows_storage_order_not_a_rule():
    # The same two edges inserted in the other order are attributed to the
    # other type: which relation a first-discovery hop reports depends on
    # insertion order of the stored rows (dict order), not on any documented rule.
    call_first = _trace(
        _graph([(A, B, "CALL"), (A, B, "INHERITS")]), A, rel=("CALL", "INHERITS")
    )
    inherits_first = _trace(
        _graph([(A, B, "INHERITS"), (A, B, "CALL")]), A, rel=("CALL", "INHERITS")
    )
    assert call_first.hops[0].relation_type == "CALL"
    assert inherits_first.hops[0].relation_type == "INHERITS"


# --- Self-reference ---------------------------------------------------------


def test_self_loop_is_stored_and_dropped_by_trace():
    meta = {(A, A, "CALL"): {"call_sites": [7], "count": 1, "confidence": 1.0}}
    graph = _graph([(A, A, "CALL")], meta)
    result = _trace(graph, A)
    assert result.hops == []  # start is visited first; the loop is never a hop
    assert result.truncated is False and result.depth_limited is False
    assert _adjacency(graph, A, "outgoing", "CALL") == [A]
    assert graph.get_edge_metadata(A, A, "CALL")["call_sites"] == [7]


# --- Cycle ------------------------------------------------------------------


def test_cycle_terminates_and_reports_the_closing_edge_nowhere():
    graph = _graph([(A, B, "CALL"), (B, C, "CALL"), (C, A, "CALL")])
    result = _trace(graph, A, depth=10)
    assert [h.canonical_id for h in result.hops] == [B, C]
    assert result.truncated is False and result.depth_limited is False
    assert _adjacency(graph, C, "outgoing", "CALL") == [A]  # edge exists, not a hop


# --- Call sites -------------------------------------------------------------


def test_call_site_evidence_survives_into_the_hop_in_recorded_order():
    meta = {
        (A, B, "CALL"): {"call_sites": [28, 28, 29, 29], "count": 4, "confidence": 1.0}
    }
    result = _trace(_graph([(A, B, "CALL")], meta), A)
    assert result.hops[0].metadata["call_sites"] == [28, 28, 29, 29]
    assert result.hops[0].metadata["count"] == 4


def test_an_edge_without_metadata_has_empty_evidence_not_zeros():
    result = _trace(_graph([(A, B, "CALL")]), A)
    assert result.hops[0].metadata == {}


# --- Reverse traversal ------------------------------------------------------


def test_reverse_hop_carries_the_stored_forward_edge_evidence():
    # B calls A; walking incoming from A reaches B, and the evidence is the
    # caller's (B -> A) record, the call sites of B's body.
    meta = {(B, A, "CALL"): {"call_sites": [3], "count": 1, "confidence": 1.0}}
    result = _trace(_graph([(B, A, "CALL")], meta), A, direction="reverse")
    hop = result.hops[0]
    assert hop.canonical_id == B and hop.parent_canonical_id == A
    assert hop.metadata["call_sites"] == [3]
    # The hop itself has no from/to: orientation must be inferred from `direction`.
    assert not hasattr(hop, "from_id") and not hasattr(hop, "to_id")


# --- External symbols -------------------------------------------------------


def test_external_target_is_a_hop_and_a_gap_and_costs_node_allowance():
    ext = "EXTERNAL_SYMBOL:client.request"
    graph = _graph([(A, ext, "CALL"), (A, B, "CALL")])
    result = _trace(graph, A)
    assert {h.canonical_id for h in result.hops} == {ext, B}
    assert [g.canonical_id for g in result.gaps] == [ext]
    # #548: never "external" (spec 028 FR-050); a withheld target is named.
    assert "unresolved symbol or module" in result.gaps[0].reason  # no state


def test_placeholders_sort_before_code_and_can_exhaust_the_node_allowance():
    edges = [(A, f"EXTERNAL_SYMBOL:x{i:02d}", "CALL") for i in range(40)]
    edges += [(A, f"m.py#callee{i}", "CALL") for i in range(3)]
    result = _trace(_graph(edges), A, nodes=12)
    assert result.truncated is True
    assert len(result.hops) == 12
    assert all(h.canonical_id.startswith("EXTERNAL_SYMBOL:") for h in result.hops)
    assert not any(h.canonical_id.startswith("m.py#") for h in result.hops)


def test_a_missing_edge_and_an_unresolved_target_look_different():
    unresolved = _trace(_graph([(A, "EXTERNAL_SYMBOL:foo", "CALL")]), A)
    missing = _trace(_graph([(A, B, "INHERITS")]), A)
    assert len(unresolved.gaps) == 1  # a recorded, unresolved name
    assert missing.hops == [] and missing.gaps == []  # nothing recorded, no gap


# --- Caps -------------------------------------------------------------------


def test_depth_limit_is_reported_separately_from_the_node_cap():
    chain = [(A, B, "CALL"), (B, C, "CALL"), (C, D, "CALL")]
    result = _trace(_graph(chain), A, depth=2)
    assert [h.canonical_id for h in result.hops] == [B, C]
    assert result.depth_limited is True and result.truncated is False


def test_node_cap_reached_exactly_is_not_reported_truncated():
    result = _trace(_graph([(A, B, "CALL"), (A, C, "CALL")]), A, nodes=2)
    assert len(result.hops) == 2 and result.truncated is False


def test_node_cap_exceeded_is_truncated_and_hides_the_rest():
    result = _trace(
        _graph([(A, B, "CALL"), (A, C, "CALL"), (A, D, "CALL")]), A, nodes=2
    )
    assert len(result.hops) == 2 and result.truncated is True


# --- Depth-one trace versus direct adjacency --------------------------------


def test_depth_one_trace_equals_adjacency_for_one_type_without_loops():
    graph = _graph([(A, B, "CALL"), (A, C, "CALL"), (D, A, "CALL")])
    out = _trace(graph, A, depth=1)
    assert sorted(h.canonical_id for h in out.hops) == _adjacency(
        graph, A, "outgoing", "CALL"
    )
    inc = _trace(graph, A, direction="reverse", depth=1)
    assert sorted(h.canonical_id for h in inc.hops) == _adjacency(
        graph, A, "incoming", "CALL"
    )


def test_depth_one_trace_differs_from_adjacency_for_loops_and_multiple_types():
    graph = _graph([(A, A, "CALL"), (A, B, "CALL"), (A, B, "INHERITS")])
    trace = _trace(graph, A, rel=("CALL", "INHERITS"), depth=1)
    edges = sum(
        len(_adjacency(graph, A, "outgoing", rel)) for rel in ("CALL", "INHERITS")
    )
    assert len(trace.hops) == 1 and edges == 3
