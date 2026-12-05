"""Tolerance logic and identity digests of the Phase 6 cost tools (#471).

Pure functions only: no database, network or Linux-only call.
"""

import pytest

from scripts import occurrence_cost_lib as lib

MIB = lib.MIB


def stage_rows(stage, baseline, candidate):
    """Single-sample tests exercise the bounds, not the noise criterion."""
    return lib.evaluate_stage(stage, baseline, candidate, min_trials=1)


def sample(
    seconds=10.0,
    rss=400 * MIB,
    wal=1_000_000,
    occurrences=3000,
    blocks=100_000,
    nodes=1_000_000,
    **extra,
):
    return {
        "elapsed_seconds": seconds,
        "worker_peak_rss_bytes": rss,
        "wal_bytes": wal,
        "occurrences": occurrences,
        "relations_before": {"document_nodes": 0, "declaration_blocks": 0},
        "relations_after": {
            "document_nodes": nodes,
            "declaration_blocks": blocks,
            "vectors": 50_000_000,
        },
        **extra,
    }


def verdicts(rows):
    return {r["measure"]: r["verdict"] for r in rows}


def test_wall_time_bound_is_the_larger_of_relative_and_absolute():
    # 0.4 s on a 2 s baseline exceeds 10% (0.2 s) but is inside the 500 ms floor.
    rows = stage_rows("full", [sample(2.0)], [sample(2.4)])
    assert verdicts(rows)["wall_seconds"] == "pass"
    # 0.7 s on a 2 s baseline exceeds both allowances.
    rows = stage_rows("full", [sample(2.0)], [sample(2.7)])
    assert verdicts(rows)["wall_seconds"] == "fail"
    # On a long ingest the relative allowance grows: 50 s on 600 s is 8%.
    rows = stage_rows("full", [sample(600.0)], [sample(650.0)])
    assert verdicts(rows)["wall_seconds"] == "pass"


def test_rss_per_occurrence_is_diagnostic_and_never_fails_a_run():
    baseline = [sample(rss=400 * MIB)]
    candidate = [sample(rss=400 * MIB + 40 * MIB, occurrences=3000)]
    rows = {r["measure"]: r for r in stage_rows("full", baseline, candidate)}
    assert rows["peak_rss"]["verdict"] == "pass"
    # 40 MiB / 3000 is about 13.98 KiB, far above 2 KiB, yet only diagnostic.
    assert rows["peak_rss_per_occurrence"]["verdict"] == "diagnostic"
    assert "not a hard limit" in rows["peak_rss_per_occurrence"]["note"]


def test_rss_floor_protects_small_runs_and_relative_bound_scales():
    rows = stage_rows("full", [sample(rss=100 * MIB)], [sample(rss=140 * MIB)])
    assert verdicts(rows)["peak_rss"] == "pass"
    rows = stage_rows("full", [sample(rss=100 * MIB)], [sample(rss=160 * MIB)])
    assert verdicts(rows)["peak_rss"] == "fail"
    rows = stage_rows("full", [sample(rss=2000 * MIB)], [sample(rss=2090 * MIB)])
    assert verdicts(rows)["peak_rss"] == "pass"  # 4.5% of 2000 MiB


def test_wal_has_a_noise_floor_and_a_per_occurrence_guard():
    base = [sample(wal=100_000)]
    # +60 KiB is inside the 64 KiB floor; 3000 occurrences makes 20 B each.
    ok = stage_rows("unchanged", base, [sample(wal=100_000 + 60 * 1024)])
    assert verdicts(ok)["wal"] == "pass"
    assert verdicts(ok)["wal_per_occurrence"] == "pass"
    # Within 5% of a large baseline but 600 B per occurrence: the guard fails.
    big = stage_rows("full", [sample(wal=100_000_000)], [sample(wal=101_800_000)])
    assert verdicts(big)["wal"] == "pass"
    assert verdicts(big)["wal_per_occurrence"] == "fail"


def test_per_occurrence_wal_guard_is_skipped_for_tiny_corpora():
    rows = stage_rows(
        "full", [sample(wal=0, occurrences=2)], [sample(wal=10_000, occurrences=2)]
    )
    assert "wal_per_occurrence" not in verdicts(rows)


def test_storage_counts_blocks_plus_node_growth_per_occurrence():
    baseline = [sample(nodes=1_000_000, blocks=0, occurrences=0)]
    candidate = [sample(nodes=1_050_000, blocks=300_000, occurrences=3000)]
    rows = {r["measure"]: r for r in stage_rows("full", baseline, candidate)}
    assert rows["storage_per_occurrence"]["delta"] == pytest.approx(350_000 / 3000)
    assert rows["storage_per_occurrence"]["verdict"] == "pass"  # 116.7 B <= 150 B
    heavy = [sample(nodes=1_050_000, blocks=500_000, occurrences=3000)]
    rows = {r["measure"]: r for r in stage_rows("full", baseline, heavy)}
    assert rows["storage_per_occurrence"]["verdict"] == "fail"  # 183 B


def test_storage_is_only_gated_on_the_full_stage():
    rows = stage_rows("unchanged", [sample()], [sample()])
    assert "storage_per_occurrence" not in verdicts(rows)


def identity(**overrides):
    base = {
        "node_count": 10,
        "canonical_ids_sha256": "a",
        "relationship_count": 5,
        "relationships_sha256": "b",
        "vector_row_count": 20,
        "vector_rows_sha256": "c",
        "identity_pairs_sha256": "d",
    }
    return {**base, **overrides}


def test_equivalence_ignores_uuids_across_databases_but_not_ids_or_edges():
    common = {"embedded_artifacts": 7, "corpus_sha256": "x"}
    base = [{**common, "identity": identity(identity_pairs_sha256="uuid-set-1")}]
    same_graph_new_uuids = [
        {**common, "identity": identity(identity_pairs_sha256="uuid-set-2")}
    ]
    assert lib.evaluate_equivalence(base, same_graph_new_uuids)["verdict"] == "pass"
    moved = [{**common, "identity": identity(canonical_ids_sha256="z")}]
    result = lib.evaluate_equivalence(base, moved)
    assert result["verdict"] == "fail"
    assert "canonical_ids_sha256 differs" in result["problems"][0]
    reembedded = [{**common, "embedded_artifacts": 8, "identity": identity()}]
    assert lib.evaluate_equivalence(base, reembedded)["verdict"] == "fail"


def test_uuid_stability_is_judged_within_one_database():
    stable = {"document_id_survival": {"changed_count": 0, "removed": 0}}
    churned = {"document_id_survival": {"changed_count": 2, "removed": 0}}
    assert lib.uuid_stability([stable, stable])["verdict"] == "pass"
    assert lib.uuid_stability([stable, churned])["verdict"] == "fail"
    assert lib.uuid_stability([{}])["verdict"] == "missing"


def test_document_id_survival_counts_preserved_changed_new_and_removed():
    before = [("a", "1"), ("b", "2"), ("c", "3")]
    after = [("a", "1"), ("b", "9"), ("d", "4")]
    result = lib.document_id_survival(before, after)
    assert result == {
        "preserved": 1,
        "changed": ["b"],
        "changed_count": 1,
        "new": 1,
        "removed": 1,
    }


def test_identity_digests_are_order_independent_and_separate_uuids_from_ids():
    nodes = [("b", "2"), ("a", "1")]
    first = lib.identity_summary(nodes, [("a", "b", "CALL")], [("a", 0, "m")])
    second = lib.identity_summary(
        list(reversed(nodes)), [("a", "b", "CALL")], [("a", 0, "m")]
    )
    assert first == second
    other_uuids = lib.identity_summary(
        [("b", "7"), ("a", "8")], [("a", "b", "CALL")], [("a", 0, "m")]
    )
    assert other_uuids["canonical_ids_sha256"] == first["canonical_ids_sha256"]
    assert other_uuids["identity_pairs_sha256"] != first["identity_pairs_sha256"]


def test_wal_stat_delta_separates_full_page_images():
    delta = lib.wal_stat_delta(
        {"records": 10, "fpi": 1, "bytes": 1000},
        {"records": 60, "fpi": 4, "bytes": 1000 + 3 * 8192 + 5000},
    )
    assert delta["records"] == 50 and delta["fpi"] == 3
    assert delta["bytes_excluding_full_page_images"] == 5000
    assert lib.wal_stat_delta(None, {"records": 1, "fpi": 0, "bytes": 1}) is None


def test_allocation_overhead_is_allocated_over_live_payload():
    assert lib.allocation_overhead(0, 8192) is None
    assert lib.allocation_overhead(4096, 8192) == 2.0


def test_churn_is_judged_against_a_fresh_load():
    assert lib.churn_verdict(1_000_000, 1_400_000)["verdict"] == "pass"
    assert lib.churn_verdict(1_000_000, 1_600_000)["verdict"] == "fail"


def test_paired_trials_must_be_equal_and_non_empty():
    with pytest.raises(ValueError):
        stage_rows("full", [sample()], [sample(), sample()])
    with pytest.raises(ValueError):
        stage_rows("full", [], [])


def test_corpus_digest_depends_on_paths_and_content_not_git_history(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref")
    first = lib.corpus_digest(tmp_path)
    (tmp_path / ".git" / "HEAD").write_text("other")
    assert lib.corpus_digest(tmp_path) == first
    (tmp_path / "a.py").write_text("x = 2\n")
    assert lib.corpus_digest(tmp_path) != first
    (tmp_path / "a.py").rename(tmp_path / "b.py")
    assert lib.corpus_digest(tmp_path) != first


def reads(**overrides):
    base = {
        "max_queries_any_page": 4,
        "max_bytes_scanned_any_page": 3000,
        "first_page": {"milliseconds": 1.0},
        "last_page": {"milliseconds": 2.5},
        "warm": {"first": {"p95_ms": 3.0}, "last": {"p95_ms": 4.0}},
    }
    return {**base, **overrides}


def test_bounded_read_limits_and_late_page_allowance():
    assert {r["verdict"] for r in lib.evaluate_reads(reads())} == {"pass"}
    # 2.9 ms late vs 1 ms first: over 2x but inside first + 2 ms.
    ok = lib.evaluate_reads(reads(last_page={"milliseconds": 2.9}))
    assert verdicts(ok)["late_page_vs_first"] == "pass"
    slow = lib.evaluate_reads(reads(last_page={"milliseconds": 3.5}))
    assert verdicts(slow)["late_page_vs_first"] == "fail"
    five = lib.evaluate_reads(reads(max_queries_any_page=5))
    assert verdicts(five)["read_queries_per_page"] == "fail"
    big = lib.evaluate_reads(reads(max_bytes_scanned_any_page=lib.MIB + 1))
    assert verdicts(big)["read_bytes_scanned"] == "fail"
    p95 = lib.evaluate_reads(
        reads(warm={"first": {"p95_ms": 60}, "last": {"p95_ms": 1}})
    )
    assert verdicts(p95)["warm_p95_first_page"] == "fail"


def test_only_benchmark_databases_are_writable():
    ok = [
        "occurrence_baseline_test",
        "occurrence_candidate_test",
        "occurrence_candidate_c2_t3_a1b2c3_test",
    ]
    bad = [
        "ingestion_test",
        "postgres",
        "occurrence_other_test",
        "occurrence_candidate",
        "",
        None,
    ]
    assert all(lib.is_benchmark_database(n) for n in ok)
    assert not any(lib.is_benchmark_database(n) for n in bad)


def wall(candidate_seconds):
    """Baseline 10 s each trial: the wall bound is max(10%, 0.5 s) = 1.0 s."""
    base = [sample(10.0) for _ in candidate_seconds]
    cand = [sample(s) for s in candidate_seconds]
    row = {
        r["measure"]: r
        for r in lib.evaluate_stage("unchanged", base, cand)  # default 5 trials
    }
    return row["wall_seconds"]


def test_values_on_one_side_of_the_bound_are_decided_however_wide_the_spread():
    assert wall([10.0, 10.1, 10.2, 10.3, 10.4])["verdict"] == "pass"
    assert wall([14.0, 15.0, 16.0, 12.0, 20.0])["verdict"] == "fail"
    assert wall([10.0, 10.2, 10.1, 10.0, 10.9])["verdict"] == "pass"


def test_values_straddling_the_bound_with_a_wide_spread_are_inconclusive():
    row = wall([10.0, 10.0, 11.5, 12.5, 10.2])  # deltas 0 .. 2.5 around a 1.0 s bound
    assert row["verdict"] == "inconclusive"
    assert row["trials"] == 5 and row["range"] == [0.0, 2.5]
    assert "straddle" in row["reason"]


def test_values_straddling_the_bound_within_a_narrow_spread_follow_the_median():
    narrow = wall([10.8, 10.9, 11.1, 11.2, 10.95])  # deltas 0.8 .. 1.2, spread 0.4
    assert narrow["verdict"] == "pass" and narrow["range"][1] > 1.0


def test_fewer_than_the_minimum_trials_cannot_give_a_verdict():
    row = wall([10.0, 10.0, 10.0])
    assert row["verdict"] == "inconclusive" and "3 paired trials" in row["reason"]
    rows = lib.evaluate_stage("unchanged", [sample()] * 3, [sample()] * 3, min_trials=3)
    assert {r["verdict"] for r in rows} <= {"pass", "diagnostic"}


def test_diagnostics_are_never_made_inconclusive():
    base = [sample(10.0, rss=100 * MIB)] * 5
    cand = [sample(10.0, rss=r * MIB) for r in (100, 200, 400, 150, 90)]
    rows = {r["measure"]: r for r in lib.evaluate_stage("full", base, cand)}
    assert rows["peak_rss_per_occurrence"]["verdict"] == "diagnostic"
    assert rows["peak_rss"]["verdict"] in ("pass", "fail", "inconclusive")


def test_churn_is_judged_on_the_blocks_table_alone_with_its_bytes_reported():
    row = lib.churn_verdict(8 * MIB, 12 * MIB)
    assert row["verdict"] == "pass" and row["fresh_bytes"] == 8 * MIB
    assert lib.churn_verdict(8 * MIB, 13 * MIB)["verdict"] == "fail"
    assert "pages" in lib.churn_verdict(100_000, 120_000)["note"]


@pytest.mark.parametrize(
    "configured,expected,ok",
    [
        ("http://127.0.0.1:8121", "http://127.0.0.1:8121", True),
        ("http://127.0.0.1:8121/", "http://127.0.0.1:8121", True),
        ("http://localhost:8121", "http://localhost:8121", True),
        ("http://[::1]:8121", "http://[::1]:8121", True),
        # The default the ingestion settings fall back to: the leak (#471).
        ("http://vector_store_service:8002", "http://127.0.0.1:8121", False),
        ("http://127.0.0.1:8002", "http://127.0.0.1:8121", False),
        ("http://vector.example.com:8121", "http://vector.example.com:8121", False),
    ],
)
def test_vector_store_setting_must_be_the_benchmark_loopback_service(
    configured, expected, ok
):
    if ok:
        lib.require_isolated_vector_store(configured, expected)
    else:
        with pytest.raises(ValueError):
            lib.require_isolated_vector_store(configured, expected)
