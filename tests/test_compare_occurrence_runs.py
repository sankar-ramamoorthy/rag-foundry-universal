"""Result loading and rendering of the paired comparison tool (#471)."""

import json

from scripts import compare_occurrence_runs as compare

MIB = 1024 * 1024


def run(seconds, nodes=1_000_000, blocks=0, occurrences=0, canonical="a"):
    return {
        "elapsed_seconds": seconds,
        "worker_peak_rss_bytes": 400 * MIB,
        "wal_bytes": 1_000_000,
        "occurrences": occurrences,
        "embedded_artifacts": 5,
        "corpus_sha256": "x",
        "relations_before": {"document_nodes": 0, "declaration_blocks": 0},
        "relations_after": {"document_nodes": nodes, "declaration_blocks": blocks},
        "identity": {
            "node_count": 3,
            "canonical_ids_sha256": canonical,
            "relationship_count": 2,
            "relationships_sha256": "r",
            "vector_row_count": 4,
            "vector_rows_sha256": "v",
        },
        "document_id_survival": {"changed_count": 0, "removed": 0},
    }


def write(base, role, trial, stage, data):
    folder = base / "c1" / role
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"trial{trial}-{stage}.json").write_text(json.dumps(data))


def test_only_trials_present_in_both_arms_are_paired(tmp_path):
    for trial in (1, 2):
        write(tmp_path, "baseline", trial, "full", run(10))
    write(tmp_path, "candidate", 1, "full", run(10.2, blocks=100, occurrences=50))
    data = compare.report(tmp_path)
    assert data["c1"]["trials"]["full"] == 1
    wall = {r["measure"]: r for r in data["c1"]["full"]}["wall_seconds"]
    assert wall["verdict"] == "pass"


def test_missing_stage_and_reads_are_reported_and_exit_code_is_two(
    tmp_path, monkeypatch, capsys
):
    write(tmp_path, "baseline", 1, "full", run(10))
    write(tmp_path, "candidate", 1, "full", run(10, blocks=10, occurrences=5))
    monkeypatch.setattr("sys.argv", ["compare", str(tmp_path)])
    assert compare.main() == 2
    out = capsys.readouterr().out
    assert "missing" in out and "| full | wall_seconds" in out


def test_failed_tolerance_exits_zero_unless_strict(tmp_path, monkeypatch):
    for stage in ("full", "unchanged", "edited"):
        write(tmp_path, "baseline", 1, stage, run(10))
        write(tmp_path, "candidate", 1, stage, run(30, blocks=10, occurrences=5))
    folder = tmp_path / "c1" / "candidate"
    (folder / "reads.json").write_text(
        json.dumps(
            {
                "max_queries_any_page": 4,
                "max_bytes_scanned_any_page": 10,
                "first_page": {"milliseconds": 1},
                "last_page": {"milliseconds": 1},
                "warm": {"first": {"p95_ms": 1}, "last": {"p95_ms": 1}},
            }
        )
    )
    (folder / "churn.json").write_text(
        json.dumps(
            {
                "relations_after_vacuum": {
                    "document_nodes": 1_000_000,
                    "declaration_blocks": 10,
                }
            }
        )
    )
    monkeypatch.setattr("sys.argv", ["compare", str(tmp_path)])
    assert compare.main() == 0
    monkeypatch.setattr("sys.argv", ["compare", str(tmp_path), "--strict"])
    assert compare.main() == 1


def test_directories_without_an_arm_folder_are_not_corpora(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "vector.log").write_text("x")
    write(tmp_path, "baseline", 1, "full", run(10))
    write(tmp_path, "candidate", 1, "full", run(10))
    assert list(compare.report(tmp_path)) == ["c1"]
