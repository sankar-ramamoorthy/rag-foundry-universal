"""Pure helpers for the Phase 6 occurrence cost measurements (#471).

No database, no network and no Linux-only calls, so the identity digests, the
paired comparison and the tolerance verdicts are unit-tested on any host. The
runner (measure_occurrence_ingestion.py) collects raw samples; the comparison
tool (compare_occurrence_runs.py) applies `evaluate_corpus` to them.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
from urllib.parse import urlparse

KIB = 1024
MIB = 1024 * 1024
PAGE_BYTES = 8192

# Proposed tolerances (DOCS/evaluations/declaration-survival/operational-acceptance.md).
# Each bound is the LARGER of a relative and an absolute allowance, so it does
# not tighten as the repository grows. They are proposals until recorded in #471.
WALL_RELATIVE, WALL_FLOOR_SECONDS = 0.10, 0.5
RSS_RELATIVE, RSS_FLOOR_BYTES = 0.05, 50 * MIB
WAL_RELATIVE, WAL_FLOOR_BYTES = 0.05, 64 * KIB
STORAGE_BYTES_PER_OCCURRENCE = 150
STORAGE_SHARE_OF_GROWTH = 0.05
WAL_BYTES_PER_OCCURRENCE, WAL_PER_OCCURRENCE_MIN_OCCURRENCES = 200, 1000
CHURN_RATIO = 1.5
# Noise criterion (owner decision 2026-12-04). Five paired trials are the
# minimum for a verdict; a measure whose paired values straddle its bound with
# a spread larger than the bound itself is `inconclusive` and is repeated, up
# to MAX_TRIALS paired trials in all. After that it stays inconclusive and is
# the owner's decision.
MIN_TRIALS, MAX_TRIALS = 5, 10
# Diagnostic only (owner decision 2026-12-03): reported, never a verdict.
RSS_DIAGNOSTIC_BYTES_PER_OCCURRENCE = 2 * KIB


BENCHMARK_DATABASE = re.compile(r"occurrence_(baseline|candidate)(_[a-z0-9]+)*_test")


def is_benchmark_database(name):
    """The runner may only write to a database created for this benchmark."""
    return bool(name) and BENCHMARK_DATABASE.fullmatch(name) is not None


def require_isolated_vector_store(configured, expected):
    """Fail closed unless every vector-store call stays on the benchmark service.

    The post-completion stale-vector cleanup reads `VECTOR_STORE_SERVICE_URL`
    from settings instead of the injected pipeline's store, so it must be
    pointed at the same loopback service or it reaches the default host.
    """
    if str(configured).rstrip("/") != str(expected).rstrip("/"):
        raise ValueError(
            f"Vector store setting {configured!r} is not the benchmark service "
            f"{expected!r}"
        )
    if urlparse(str(configured)).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("The benchmark vector service must be on loopback")


def corpus_digest(corpus):
    """Fingerprint an exported corpus: file paths and contents, not git history."""
    digest = hashlib.sha256()
    for folder, directories, files in os.walk(corpus):
        directories[:] = sorted(d for d in directories if d != ".git")
        for name in sorted(files):
            path = Path(folder) / name
            relative = path.relative_to(corpus).as_posix().encode()
            digest.update(relative + b"\x00")
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def rows_digest(rows):
    """Order-independent, locale-independent digest of a list of tuples."""
    digest = hashlib.sha256()
    for line in sorted(json.dumps(list(r), ensure_ascii=False) for r in rows):
        digest.update(line.encode("utf-8") + b"\n")
    return digest.hexdigest()


def identity_summary(nodes, relationships, vectors):
    """Database-level identity of one ingested repository.

    nodes: (canonical_id, document_id); relationships: (from_canonical_id,
    to_canonical_id, relation_type); vectors: (canonical_id, chunk_index,
    chunk_text_md5). Document UUIDs are deliberately absent from the
    cross-database digests: independently created databases mint different
    UUIDs, so only `identity_pairs_sha256` (same database, across stages) may
    carry them.
    """
    return {
        "node_count": len(nodes),
        "canonical_ids_sha256": rows_digest([(c,) for c, _ in nodes]),
        "identity_pairs_sha256": rows_digest(nodes),
        "relationship_count": len(relationships),
        "relationships_sha256": rows_digest(relationships),
        "vector_row_count": len(vectors),
        "vector_rows_sha256": rows_digest(vectors),
    }


def document_id_survival(previous, current):
    """Within ONE database: how many canonical IDs kept their document UUID."""
    before, after = dict(previous), dict(current)
    shared = before.keys() & after.keys()
    return {
        "preserved": sum(before[k] == after[k] for k in shared),
        "changed": sorted(k for k in shared if before[k] != after[k])[:20],
        "changed_count": sum(before[k] != after[k] for k in shared),
        "new": len(after.keys() - before.keys()),
        "removed": len(before.keys() - after.keys()),
    }


def wal_stat_delta(before, after):
    """pg_stat_wal counters are cluster-wide: valid only on a dedicated instance."""
    if before is None or after is None:
        return None
    delta = {k: after[k] - before[k] for k in ("records", "fpi", "bytes")}
    delta["bytes_excluding_full_page_images"] = max(
        0, delta["bytes"] - delta["fpi"] * PAGE_BYTES
    )
    return delta


def allocation_overhead(live_payload_bytes, allocated_bytes):
    """Allocated relation bytes per live payload byte (page, TOAST, index overhead)."""
    if not live_payload_bytes:
        return None
    return allocated_bytes / live_payload_bytes


def declaration_storage_bytes(sample, baseline_sample):
    """declaration_blocks total plus the document_nodes growth over baseline."""
    after = sample["relations_after"]
    blocks = after.get("declaration_blocks", 0)
    nodes = after.get("document_nodes", 0) - baseline_sample["relations_after"].get(
        "document_nodes", 0
    )
    return blocks + nodes


def relation_growth(sample):
    before, after = sample["relations_before"], sample["relations_after"]
    return sum(after.values()) - sum(before.get(k, 0) for k in after)


def _allowed(base_median, relative, floor):
    return max(base_median * relative, floor)


def _verdict(name, delta, allowed, unit, *, gate=True, note=None):
    row = {
        "measure": name,
        "delta": delta,
        "allowed": allowed,
        "unit": unit,
        "verdict": "pass" if delta <= allowed else "fail",
    }
    if not gate:
        row["verdict"] = "diagnostic"
    if note:
        row["note"] = note
    return row


def _paired(baseline, candidate, getter):
    pairs = list(zip(baseline, candidate, strict=True))
    base = [getter(b) for b, _ in pairs]
    cand = [getter(c) for _, c in pairs]
    deltas = [c - b for b, c in zip(base, cand, strict=True)]
    return median(base), deltas


def _noisy_verdict(name, values, allowed, unit, min_trials, *, gate=True, note=None):
    """Verdict on the median of per-trial values, with the noise criterion.

    The median decides pass or fail. The measure is `inconclusive` instead when
    fewer than `min_trials` trials exist (noise cannot be assessed), or when the
    values straddle the bound (some within it, some beyond it) and their spread
    exceeds the bound itself. Values that all fall on one side of the bound are
    decided however large their spread is.
    """
    row = _verdict(name, median(values), allowed, unit, gate=gate, note=note)
    row["range"] = [min(values), max(values)]
    row["trials"] = len(values)
    if not gate:
        return row
    straddles = min(values) <= allowed < max(values)
    spread = max(values) - min(values)
    if len(values) < min_trials:
        row["verdict"] = "inconclusive"
        row["reason"] = f"{len(values)} paired trials, {min_trials} required"
    elif straddles and spread > abs(allowed):
        row["verdict"] = "inconclusive"
        row["reason"] = (
            f"paired values straddle the bound with a spread of {spread:.4g} "
            f"{unit} over a bound of {allowed:.4g} {unit}"
        )
    return row


def evaluate_stage(stage, baseline, candidate, min_trials=MIN_TRIALS):
    """Verdicts for one corpus and stage from alternating paired trials.

    baseline and candidate are equal-length lists of runner samples, paired by
    trial index. A failed verdict is an owner decision, not an automatic block.
    """
    if len(baseline) != len(candidate) or not baseline:
        raise ValueError("Paired trials require equal, non-empty sample lists")
    occurrences = max((c.get("occurrences") or 0) for c in candidate)
    rows = []
    base, deltas = _paired(baseline, candidate, lambda s: s["elapsed_seconds"])
    rows.append(
        _noisy_verdict(
            "wall_seconds",
            deltas,
            _allowed(base, WALL_RELATIVE, WALL_FLOOR_SECONDS),
            "s",
            min_trials,
        )
    )
    base, deltas = _paired(baseline, candidate, lambda s: s["worker_peak_rss_bytes"])
    rows.append(
        _noisy_verdict(
            "peak_rss",
            deltas,
            _allowed(base, RSS_RELATIVE, RSS_FLOOR_BYTES),
            "B",
            min_trials,
        )
    )
    if occurrences:
        rows.append(
            _verdict(
                "peak_rss_per_occurrence",
                median(deltas) / occurrences,
                RSS_DIAGNOSTIC_BYTES_PER_OCCURRENCE,
                "B",
                gate=False,
                note="diagnostic only, not a hard limit",
            )
        )
    base, deltas = _paired(baseline, candidate, lambda s: s["wal_bytes"])
    wal = _noisy_verdict(
        "wal",
        deltas,
        _allowed(base, WAL_RELATIVE, WAL_FLOOR_BYTES),
        "B",
        min_trials,
    )
    stats = [c.get("wal_stat") for c in candidate]
    if all(stats):
        wal["note"] = (
            f"candidate full-page images (median): {median(s['fpi'] for s in stats)}"
            f" at {PAGE_BYTES} B each; read with the noise floor"
        )
    rows.append(wal)
    if occurrences >= WAL_PER_OCCURRENCE_MIN_OCCURRENCES:
        # Every ingest replaces the whole repository inventory, so the cost is
        # normalised by all occurrences, not by the changed file's.
        rows.append(
            _noisy_verdict(
                "wal_per_occurrence",
                [d / occurrences for d in deltas],
                WAL_BYTES_PER_OCCURRENCE,
                "B",
                min_trials,
            )
        )
    if stage == "full" and occurrences:
        per_trial = [
            declaration_storage_bytes(c, b) for b, c in zip(baseline, candidate)
        ]
        growth = [relation_growth(c) for c in candidate]
        rows.append(
            _noisy_verdict(
                "storage_per_occurrence",
                [p / occurrences for p in per_trial],
                STORAGE_BYTES_PER_OCCURRENCE,
                "B",
                min_trials,
            )
        )
        rows.append(
            _noisy_verdict(
                "storage_share_of_growth",
                [p / g for p, g in zip(per_trial, growth) if g > 0],
                STORAGE_SHARE_OF_GROWTH,
                "ratio",
                min_trials,
                gate=occurrences >= WAL_PER_OCCURRENCE_MIN_OCCURRENCES,
                note="informational below 1,000 occurrences",
            )
        )
    return rows


def evaluate_equivalence(baseline, candidate):
    """Mandatory identity of canonical IDs, edges, vectors and embedded artifacts.

    Document UUIDs are NOT compared across the two independently created
    databases; UUID stability is checked within one database by `uuid_stability`.
    """
    problems = []
    for index, (b, c) in enumerate(zip(baseline, candidate, strict=True)):
        for key in (
            "node_count",
            "canonical_ids_sha256",
            "relationship_count",
            "relationships_sha256",
            "vector_row_count",
            "vector_rows_sha256",
        ):
            if b["identity"][key] != c["identity"][key]:
                problems.append(f"trial {index}: {key} differs")
        if b["embedded_artifacts"] != c["embedded_artifacts"]:
            problems.append(f"trial {index}: embedded artifact count differs")
        if b["corpus_sha256"] != c["corpus_sha256"]:
            problems.append(f"trial {index}: corpus digest differs")
    return {
        "measure": "equivalence",
        "verdict": "fail" if problems else "pass",
        "problems": problems,
    }


def uuid_stability(unchanged_samples):
    """One database, across stages: an unchanged re-ingest keeps every UUID."""
    survivals = [s.get("document_id_survival") for s in unchanged_samples]
    if not survivals or any(s is None for s in survivals):
        return {"measure": "uuid_stability", "verdict": "missing"}
    ok = all(s["changed_count"] == 0 and s["removed"] == 0 for s in survivals)
    return {
        "measure": "uuid_stability",
        "verdict": "pass" if ok else "fail",
        "survival": survivals,
    }


def churn_verdict(fresh_blocks_bytes, churned_blocks_bytes):
    """declaration_blocks alone (heap, indexes and TOAST) after churn and VACUUM.

    The table is judged by itself (owner decision 2026-12-04): the whole of
    `document_nodes` holds file text and would hide any bloat of the blocks.
    """
    ratio = churned_blocks_bytes / fresh_blocks_bytes
    row = _verdict("storage_after_churn", ratio, CHURN_RATIO, "ratio")
    row["fresh_bytes"], row["churned_bytes"] = fresh_blocks_bytes, churned_blocks_bytes
    if fresh_blocks_bytes < MIB:
        row["note"] = (
            "fresh table under 1 MiB: relation sizes move in 8 KiB pages, "
            "read the ratio with the absolute bytes"
        )
    return row


def evaluate_corpus(trials, min_trials=MIN_TRIALS):
    """trials: {"baseline": {stage: [sample]}, "candidate": {stage: [sample]}}."""
    report = {}
    for stage in ("full", "unchanged", "edited"):
        base = trials["baseline"].get(stage)
        cand = trials["candidate"].get(stage)
        if not base or not cand:
            report[stage] = [{"measure": "missing", "verdict": "missing"}]
            continue
        report[stage] = evaluate_stage(stage, base, cand, min_trials) + [
            evaluate_equivalence(base, cand)
        ]
    unchanged = trials["candidate"].get("unchanged")
    if unchanged and "unchanged" in report:
        report["unchanged"].append(uuid_stability(unchanged))
    return report


READ_MAX_QUERIES, READ_MAX_BYTES_SCANNED = 4, MIB
READ_WARM_P95_MS = 50.0
READ_LATE_FACTOR, READ_LATE_FLOOR_MS = 2.0, 2.0


def evaluate_reads(reads):
    """Verdicts for one candidate `measure_occurrence_reads` record."""
    first = reads["first_page"]["milliseconds"]
    late = reads["last_page"]["milliseconds"]
    allowed_late = max(first * READ_LATE_FACTOR, first + READ_LATE_FLOOR_MS)
    return [
        _verdict(
            "read_queries_per_page",
            reads["max_queries_any_page"],
            READ_MAX_QUERIES,
            "queries",
        ),
        _verdict(
            "read_bytes_scanned",
            reads["max_bytes_scanned_any_page"],
            READ_MAX_BYTES_SCANNED,
            "B",
        ),
        _verdict(
            "warm_p95_first_page",
            reads["warm"]["first"]["p95_ms"],
            READ_WARM_P95_MS,
            "ms",
            note="provisional",
        ),
        _verdict(
            "warm_p95_last_page",
            reads["warm"]["last"]["p95_ms"],
            READ_WARM_P95_MS,
            "ms",
            note="provisional",
        ),
        _verdict("late_page_vs_first", late, allowed_late, "ms"),
    ]
