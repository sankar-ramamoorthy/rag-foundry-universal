import hashlib
from uuid import uuid4, UUID
import logging
from dataclasses import replace
from pathlib import Path
from collections.abc import Callable
from functools import partial

from fastapi import APIRouter, HTTPException, Form, status
from pydantic import BaseModel

from src.core import workspace
from src.core.screening import record as screening_record
from src.core.codebase.screened_tree import ScreenedTree, build_screened_tree
from src.core.database_session import get_sessionmaker
from src.core.models import IngestionRequest
from src.core.status_manager import StatusManager
from src.core.ingestion_jobs import submit_ingestion
from src.core.ingestion_ownership import AdmissionBusy, RepositoryBusy
from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
from src.core.codebase.provenance_classifier import classify_node
from src.core.codebase.source_span import (
    REASON_ARTIFACT_UNVERIFIED,
    REASON_MISMATCH,
    REASON_NO_OFFSET,
    NewlineIndex,
    window_range,
)
from src.core.codebase.structural_inventory import (
    build_structural_inventory,
    inventory_to_graph_dicts,
    walk_all_files,
)
from src.core.codebase.service_topology import (
    build_service_topology,
    service_topology_to_graph_dicts,
)
from src.core.pipeline import IngestionPipeline

from src.core.config import get_settings
from shared.source_kind import CONFIGURATION_DOC_TYPE
from shared.chunkers.selector import ChunkerFactory
from shared.embedders.factory import get_embedder
from shared.embedders.input_contract import EMBEDDING_INPUT_CONTRACT
from src.core.http_vectorstore import HttpVectorStore
from src.core.codebase.identity import build_repo_id, repo_id_as_given
from src.core.codebase.snapshot_diff import classify as classify_snapshot_diff
from src.core.repo_address import UnreadableAddress, strip_credentials
from src.core.repo_naming import derive_repo_identity
from src.core.codebase.embedding_buffer import EmbeddingBuffer
from src.core.codebase.language import language_for_path
from src.core.config import Settings
from src.core import db_utils

# -----------------------------
# Session and router
# -----------------------------
SessionLocal = get_sessionmaker()
router = APIRouter(tags=["codebase_ingest"])
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
# #608: GitPython's debug records repeat the clone command and git's stderr. It
# redacts a user name and password there, but not a token in the query string.
logging.getLogger("git").setLevel(logging.INFO)


# -----------------------------
# Temporary pipeline builder (TECH DEBT - see issue)
# -----------------------------
class NoOpValidator:
    def validate(self, text: str) -> None:
        return None


def _build_pipeline(provider: str) -> IngestionPipeline:
    settings = get_settings()

    embedder = get_embedder(
        provider=settings.EMBEDDING_PROVIDER,
        ollama_base_url=settings.OLLAMA_BASE_URL,
        ollama_model=settings.OLLAMA_EMBED_MODEL,
        ollama_batch_size=settings.OLLAMA_BATCH_SIZE,
        ollama_dimension=settings.VECTOR_DIMENSION,
    )

    vector_store = HttpVectorStore(
        base_url=settings.VECTOR_STORE_SERVICE_URL,
        provider=provider,
    )

    return IngestionPipeline(
        validator=NoOpValidator(),
        embedder=embedder,
        vector_store=vector_store,
    )


# -----------------------------
# Request / Response Models
# -----------------------------
class RepoIngestRequest(BaseModel):
    git_url: str | None = None
    local_path: str | None = None
    provider: str | None = None  # Embedding provider
    # Issue #196 (FR-005a): bypass reuse classification, always full.
    force_full_rebuild: bool = False


class RepoIngestResponse(BaseModel):
    ingestion_id: UUID
    status: str
    embed_progress: dict | None = None


def _passage_spans(node, chunks) -> list[dict]:
    """Issue #416: the line range metadata for each passage window of an artifact.

    Each window is located by the offset the chunker reported (never by
    searching for its text) and verified against the artifact text before it is
    mapped to lines. A window that cannot be verified carries an explicit
    reason and no range; a range is never guessed. The transient
    ``window_offset`` is removed from every chunk so it is not persisted.
    """
    offsets = [c.metadata.pop("window_offset", None) for c in chunks]
    start = getattr(node, "start_line", None)
    end = getattr(node, "end_line", None)
    if type(start) is not int or type(end) is not int or not 1 <= start <= end:
        return [{"range_reason": REASON_ARTIFACT_UNVERIFIED} for _ in chunks]
    text = node.text or ""
    index = NewlineIndex(text)
    spans = []
    for chunk, offset in zip(chunks, offsets):
        if offset is None:
            spans.append({"range_reason": REASON_NO_OFFSET})
            continue
        found = window_range(text, start, offset, chunk.content, index)
        if found is None or found[1] > end:
            spans.append({"range_reason": REASON_MISMATCH})
        else:
            spans.append({"start_line": found[0], "end_line": found[1]})
    return spans


def _embeddable(node) -> bool:
    """Spec 025 (#547): configuration text is stored for reading only, so it is
    never chunked, embedded or retrieved. An exception to ADR-039 recorded in
    the ADR-055 supplement."""
    if node.doc_type == CONFIGURATION_DOC_TYPE:
        return False
    return bool((node.text or "").strip())


def _chunk_and_buffer_node(pipeline, buffer, node, repo_id: str, provider: str) -> None:
    """Chunk+embed one node not eligible for reuse (T024's re-embed path)."""
    chunks = pipeline._chunk(node.text, "code", provider)
    # Issue #199 (ADR-053, Stage B2): identical inputs to the ones
    # CodebaseGraphPersistence.persist_graph classifies the DocumentNode
    # row with, so this never drifts from what's persisted -- transport,
    # not a second opinion.
    provenance = classify_node(node.relative_path, node.doc_type, node.text)
    spans = _passage_spans(node, chunks)
    for ordinal, (chunk, span) in enumerate(zip(chunks, spans)):
        chunk.metadata.update(
            **span,
            canonical_id=node.canonical_id,
            repo_id=repo_id,
            relative_path=node.relative_path,
            doc_type=node.doc_type,
            language=language_for_path(node.relative_path),
            provenance=provenance,
            source_metadata={
                **chunk.metadata.get("source_metadata", {}),
                "canonical_id": node.canonical_id,
            },
        )
        buffer.append(chunk, str(node.document_id), ordinal)


def _reuse_range_entries(pipeline, node, provider: str) -> list[dict]:
    """Issue #416 WP4: source-range entries for a reused artifact's passages.

    A reused artifact is not re-embedded, but its stored passages lack window
    ranges. Under the unchanged chunking config the windows recompute
    identically, so each is tagged exactly as the embed path would tag it, and
    sent with the SHA-256 of the window text. The vector store patches a stored
    passage only if it hashes to that digest. No embedder is involved.
    """
    if not (node.text or "").strip():
        return []
    chunks = pipeline._chunk(node.text, "code", provider)
    spans = _passage_spans(node, chunks)
    return [
        {
            "chunk_index": ordinal,
            "text_sha256": hashlib.sha256(chunk.content.encode("utf-8")).hexdigest(),
            "start_line": span.get("start_line"),
            "end_line": span.get("end_line"),
            "range_reason": span.get("range_reason"),
        }
        for ordinal, (chunk, span) in enumerate(zip(chunks, spans))
    ]


def _note_reused_node(
    pipeline, node, provider: str, provenance_map: dict, ranges_map: dict
) -> None:
    """A reuse-eligible artifact: remember the provenance and the window ranges
    to patch onto its existing vectors (nothing is chunked into the buffer or
    embedded)."""
    document_id = str(node.document_id)
    provenance_map[document_id] = classify_node(
        node.relative_path, node.doc_type, node.text
    )
    entries = _reuse_range_entries(pipeline, node, provider)
    if entries:
        ranges_map[document_id] = entries


def _range_outcome_label(outcome: dict | None, reused: int, requested: int) -> str:
    """One word for what happened to reused artifacts' source ranges. Reuse
    succeeding never implies the ranges were patched, so this is always stated
    when artifacts were reused. Precedence: unsupported, retried, partial."""
    if not requested:
        return "not_applicable"
    if not isinstance(outcome, dict):
        return "not_reported"
    if outcome["unsupported"]:
        return "unsupported"
    if outcome["retried_without_ranges"]:
        return "retried_without_ranges"
    if outcome["skipped_total"] or outcome["patched"] < requested:
        return "partial"
    return "patched"


def _report_range_outcome(
    pipeline, progress: dict, reused: int = 0, requested: int = 0
) -> None:
    """Issue #416: put the range-patch outcome in ingestion progress, which the
    status endpoint returns and which persists as the run's final result.

    A retry without ranges, an older vector store, skipped passages or a missing
    report are all visible here and in the logs. Counts only; a passage that was
    not patched keeps its previous range metadata.
    """
    if not reused:
        # A first or full ingestion reuses nothing; its progress is unchanged.
        return
    reported = getattr(pipeline._vector_store, "last_range_patch", None)
    outcome = reported if isinstance(reported, dict) else None
    label = _range_outcome_label(outcome, reused, requested)
    progress["ranges_outcome"] = label
    progress["ranges_requested"] = requested
    progress["ranges_patched"] = outcome["patched"] if outcome else 0
    progress["ranges_skipped"] = outcome["skipped_total"] if outcome else 0
    progress["ranges_retried_batches"] = (
        outcome["retried_without_ranges"] if outcome else 0
    )
    progress["ranges_unsupported"] = bool(outcome and outcome["unsupported"])
    if outcome and outcome["skipped_total"]:
        logger.warning(
            f"{outcome['skipped_total']} reused passage(s) kept their previous "
            f"range metadata; first: {outcome['skipped'][:3]}"
        )
    if label in ("retried_without_ranges", "unsupported", "not_reported"):
        logger.warning(
            f"Reused {reused} artifact(s) but range patching was not completed "
            f"({label}): {progress['ranges_patched']}/{requested} passage(s) patched"
        )


def _retag_reused_vectors(
    pipeline: IngestionPipeline,
    provenance_by_document_id: dict[str, dict],
    ingestion_id: str,
    prior_generation_id: str | None,
    source_ranges_by_document_id: dict[str, list[dict]] | None = None,
) -> set[str]:
    """Issue #196 (FR-007b, T024): bulk-carry reused artifacts' existing
    vectors forward to this generation's ingestion_id, no re-embedding.

    Issue #199 (Stage B2 incremental-reuse fix): also patches each
    reused artifact's vector-level `source_metadata.provenance` to the
    current classifier's output in the same request -- without this, a
    reused (not re-chunked/re-embedded) artifact's `/v1/rag`-visible
    provenance would silently go stale (or stay `unknown` forever)
    across every future incremental generation, even though its
    `DocumentNode.provenance` (Stage B1) is already current. See
    `DOCS/test_results/2026-09-19-stage-c-authority-aware-sufficiency.md`'s
    follow-up note for how this was found (a real production incremental
    ingest) and `provenance_classifier.classify_node`'s docstring for why
    this call is guaranteed identical to what persist_graph computed for
    the same node.
    """
    if not provenance_by_document_id:
        return set()
    if not prior_generation_id:
        raise RuntimeError("Reuse requires the prior generation id (#337)")
    document_ids = list(provenance_by_document_id)
    # CI-06 review R2 (#337): fenced to the prior generation, so rows of an
    # older generation whose cleanup failed are never relabeled as current.
    extra = {}
    if source_ranges_by_document_id:
        extra["source_ranges_by_document_id"] = source_ranges_by_document_id
    rows, retagged = pipeline._vector_store.retag_ingestion_id(
        document_ids, ingestion_id, provenance_by_document_id,
        expected_ingestion_id=prior_generation_id,
        **extra,
    )
    logger.info(
        f"Re-tagged {rows} reused vector row(s) of generation "
        f"{prior_generation_id} ({len(retagged)}/{len(document_ids)} "
        f"artifact(s)) to ingestion {ingestion_id}, provenance refreshed"
    )
    return retagged


# -----------------------------
# Batch embedding stage (F-08 / WP-S2)
# -----------------------------
def _embed_repo_artifacts(
    pipeline: IngestionPipeline,
    persistence: CodebaseGraphPersistence,
    repo_id: str,
    ingestion_id: str,
    expected_nodes: int,
    provider: str,
    settings: Settings,
    report_progress: Callable[[dict], None],
    eligible_relative_paths: frozenset = frozenset(),
    prior_generation_id: str | None = None,
) -> tuple[int, int]:
    """Page persisted artifacts; bound chunk and vector state independently.

    Missing/replaced nodes fail the attempt instead of silently losing evidence.
    Return shape retains the legacy skipped counter, now necessarily zero.

    Issue #196 (FR-006/FR-007, T024): a node whose *file* is in
    eligible_relative_paths skips chunk+embed entirely -- its existing
    vectors (still valid, R1 keeps document_id stable) are bulk re-tagged
    to this generation's ingestion_id instead, once, after paging
    completes. Default empty set preserves today's exact full-ingestion
    behavior (every node re-embedded) — required non-regression for the
    no-prior-generation case.
    """
    progress: dict = {
        "stage": "embedding",
        "nodes_processed": 0,
        "nodes_total": 0,
        "chunks_persisted": 0,
        "max_buffer_chunks": 0,
        "max_buffer_bytes": 0,
    }
    report_progress(dict(progress))  # BEFORE preflight/count/page allocation.

    # Issue #196 (R1): persist_graph now preserves document_id for a
    # canonical_id whose node row survives across generations, instead of
    # always minting a fresh one. Every node is still fully re-embedded
    # here (no skip logic yet), so make this step idempotent per
    # ingestion_id: clear any vectors already tagged with this run's
    # ingestion_id before writing fresh ones. A no-op for the normal case
    # (a fresh ingestion_id has no rows yet); guards a retried/duplicate
    # invocation of the same generation against leaving stale vector rows
    # behind for a reused document_id, where cascade-on-delete no longer
    # fires because the node itself was never deleted.
    pipeline._vector_store.delete_by_ingestion_id(ingestion_id)

    def pages():
        return persistence.iter_artifact_pages(
            repo_id,
            ingestion_id,
            page_size=settings.INGESTION_NODE_PAGE_SIZE,
            max_artifact_bytes=settings.INGESTION_MAX_ARTIFACT_BYTES,
            expected_nodes=expected_nodes,
        )

    # A bounded scan preserves Python's exact Unicode strip semantics.
    for page in pages():
        progress["nodes_total"] += sum(_embeddable(row) for row in page)
        del page
    report_progress(dict(progress))

    def acknowledged():
        progress.update(
            chunks_persisted=buffer.chunks_persisted,
            max_buffer_chunks=buffer.max_buffer_chunks,
            max_buffer_bytes=buffer.max_buffer_bytes,
        )
        report_progress(dict(progress))

    buffer = EmbeddingBuffer(
        pipeline,
        ingestion_id,
        max_chunks=settings.INGESTION_EMBED_BATCH_SIZE,
        max_bytes=settings.INGESTION_EMBED_MAX_BYTES,
        on_flush=acknowledged,
    )

    retag_provenance_by_document_id: dict[str, dict] = {}
    # Issue #416 WP4: window ranges for reused artifacts, keyed like provenance.
    reuse_ranges_by_document_id: dict[str, list[dict]] = {}

    def append_page(page):
        # Frame exit drops the last artifact's text/chunk-list references.
        for node in page:
            if not _embeddable(node):
                continue
            if node.relative_path in eligible_relative_paths:
                # FR-006/FR-007: content + chunking + embedding config all
                # match the prior generation -- carry the existing vectors
                # forward instead of re-chunking/re-embedding. Issue #199:
                # still recompute provenance here (cheap, no I/O) so the
                # retag call can refresh it too -- see
                # _retag_reused_vectors's docstring.
                _note_reused_node(
                    pipeline, node, provider,
                    retag_provenance_by_document_id, reuse_ranges_by_document_id,
                )
            else:
                _chunk_and_buffer_node(pipeline, buffer, node, repo_id, provider)
            progress["nodes_processed"] += 1

    for page in pages():
        append_page(page)
        del page  # Do not retain predecessor page during generator advancement.
        acknowledged()
    if progress["nodes_processed"] != progress["nodes_total"]:
        raise RuntimeError("Embeddable artifact count changed during embedding")
    buffer.flush()
    acknowledged()
    retagged = _retag_reused_vectors(
        pipeline, retag_provenance_by_document_id, ingestion_id, prior_generation_id,
        reuse_ranges_by_document_id,
    )
    requested = sum(len(entries) for entries in reuse_ranges_by_document_id.values())
    reuse_ranges_by_document_id.clear()
    _report_range_outcome(
        pipeline, progress, len(retag_provenance_by_document_id), requested
    )
    missing = set(retag_provenance_by_document_id) - retagged
    _embed_missing_reuse(pages, missing, pipeline, buffer, repo_id, provider)
    acknowledged()
    progress["reuse_missing_reembedded"] = len(missing)
    report_progress(dict(progress))
    return buffer.chunks_persisted, 0


def _embed_missing_reuse(pages, missing, pipeline, buffer, repo_id, provider):
    """Embed reuse-eligible artifacts the prior generation had no vectors for.

    CI-06 review R2 (#337): reuse is verified, not assumed. A new canonical_id
    in an unchanged file, or lost prior vectors, would otherwise leave the new
    generation without vectors for that artifact.
    """
    if not missing:
        return
    logger.warning(
        f"{len(missing)} reuse-eligible artifact(s) had no vectors in the prior "
        "generation; embedding them"
    )
    for page in pages():
        for node in page:
            if str(node.document_id) in missing:
                _chunk_and_buffer_node(pipeline, buffer, node, repo_id, provider)
        del page
    buffer.flush()


def _build_and_persist_graph(
    repo_path,
    repo_id,
    ingestion_id,
    persistence,
    report_stage,
    withheld=(),
):
    """Own all graph/IR references in a frame that ends before embedding.

    Issue #196 (T023): also extracts this generation's file-level content
    hashes from the graph before it goes out of scope, so the caller can
    classify a snapshot diff without retaining the graph/builder past this
    function (#160's memory discipline -- see
    test_background_worker_releases_builder_and_graph_before_embedding).

    Issue #197 (ORIENT): also builds the deterministic structural inventory
    here, in the same scope as the symbol graph, BEFORE the one
    persist_graph() call below -- not after it returns. persist_graph
    deletes any canonical_id absent from the node set it's given, so the
    symbol graph's nodes and the inventory's nodes/relationships MUST be
    merged into that single call; two separate persist_graph calls would
    have the second delete every node the first just wrote.

    Issue #221: same reasoning applies to the service-topology facts
    (ROUTE/EXPOSES_ENDPOINT/CALLS_SERVICE) -- built here and merged into
    the identical persist_graph call, not persisted separately.
    """
    report_stage("graph_build")
    builder = RepoGraphBuilder(
        repo_root=Path(repo_path),
        ingestion_id=str(ingestion_id),
        withheld=[item.path for item in withheld],
    )
    graph = builder.build()
    current_file_hashes = {
        entity["canonical_id"]: entity["content_hash"]
        for entity in graph.all_entities()
        if entity.get("content_hash") is not None
    }

    report_stage("structural_inventory")
    indexed_paths = set(graph.files.keys())
    inventory = build_structural_inventory(
        Path(repo_path),
        indexed_paths=indexed_paths,
        max_configuration_bytes=get_settings().INGESTION_MAX_ARTIFACT_BYTES,
        withheld=withheld,
    )
    inventory_nodes, inventory_relationships = inventory_to_graph_dicts(
        str(ingestion_id),
        inventory,
        indexed_paths,
        Path(repo_path),
    )

    report_stage("service_topology")
    all_files = walk_all_files(Path(repo_path))
    topology = build_service_topology(
        Path(repo_path),
        all_files,
        inventory.services,
        set(graph.entities.keys()),
    )
    topology_nodes, topology_relationships = service_topology_to_graph_dicts(
        str(ingestion_id),
        topology,
        inventory.services,
    )
    if topology.gaps:
        # Fold into the SAME generation-scoped gap list #197 already
        # persists -- one place a caller checks for "what couldn't be
        # resolved this generation," not a second, easy-to-miss list.
        inventory = replace(inventory, gaps=[*inventory.gaps, *topology.gaps])

    report_stage("graph_persist")
    stats = persistence.persist_graph(
        repo_id=repo_id,
        nodes=graph.all_entities() + inventory_nodes + topology_nodes,
        occurrences=graph.occurrences,
        relationships=(
            graph.relationships + inventory_relationships + topology_relationships
        ),
    )
    return stats, current_file_hashes, inventory


def embedding_config_identity(settings) -> str:
    """Reuse-gate identity of the vectors this deployment produces.

    FR-006 (spec 006): provider, model and dimension. CI-06 (#337): plus the
    embedding-input contract, because vectors built under another contract
    encode different text. It does not identify the model's immutable digest
    or extractor behavior; those belong to CI-03 (#313).
    """
    return (
        f"{settings.EMBEDDING_PROVIDER}:{settings.OLLAMA_EMBED_MODEL}"
        f":{settings.VECTOR_DIMENSION}d:{EMBEDDING_INPUT_CONTRACT}"
    )


def _resolve_reuse_eligibility(
    session,
    ingestion_id: UUID,
    repo_id: str,
    force_full_rebuild: bool,
    screening: bool = False,
) -> tuple[str | None, bool, dict, bool]:
    """Issue #196 (T020/T021/T025/R4/R6): resolve this generation's lineage
    and FR-006 reuse-gate identity, before cloning/graph build begins, and
    record the lineage fields that are known immediately.

    Returns (prior_generation_id, is_incremental, prior_file_hashes,
    config_matches). prior_generation_id is set for lineage whenever a
    prior generation existed, regardless of force_full_rebuild (data-
    model.md) -- it is not itself a "reuse is possible" signal; only
    is_incremental=True means FR-004's classification actually runs.
    """
    prior_generation_id = db_utils.resolve_current_generation(repo_id)
    is_incremental = prior_generation_id is not None and not force_full_rebuild

    chunking_config_version = ChunkerFactory.VERSION
    embedding_config_version = embedding_config_identity(get_settings())
    StatusManager(session).record_generation_start(
        ingestion_id,
        parent_generation_id=prior_generation_id,
        chunking_config_version=chunking_config_version,
        embedding_config_version=embedding_config_version,
    )

    prior_hashes: dict = {}
    config_matches = False
    if is_incremental:
        prior_hashes = db_utils.file_content_hashes(repo_id, prior_generation_id)
        prior_chunking_version, prior_embedding_version = (
            db_utils.generation_config_versions(prior_generation_id)
        )
        config_matches = (
            prior_chunking_version == chunking_config_version
            and prior_embedding_version == embedding_config_version
        )
        if not config_matches:
            logger.info(
                f"[{ingestion_id}] Chunking/embedding config changed since "
                f"generation {prior_generation_id[:8]} "
                f"({prior_chunking_version!r}/{prior_embedding_version!r} -> "
                f"{chunking_config_version!r}/{embedding_config_version!r}); "
                "every file will be re-embedded"
            )
        # #548 (FR-021): nothing is carried over from an unscreened generation.
        if screening and not screening_record.is_completed(
            db_utils.get_screening_record(prior_generation_id)
        ):
            config_matches = False

    return prior_generation_id, is_incremental, prior_hashes, config_matches


def _clone_repository(git_url: str, target: str) -> str:
    """Clone into target and return the commit, keeping any credential in
    the address out of errors, logs and the clone's own config (#608).
    """
    import git  # GitPython

    clean_url = strip_credentials(git_url)
    logger.debug(f"Cloning {clean_url} into {target}")
    try:
        cloned = git.Repo.clone_from(git_url, target)
        if clean_url != git_url:
            # Removing the directory afterwards can fail.
            cloned.remotes.origin.set_url(clean_url)
    except Exception as exc:
        # git may repeat parts of the address in its message, so with a
        # credential the message is withheld. "from None" keeps the original
        # exception out of the traceback.
        detail = (
            str(exc)
            if clean_url == git_url
            else f"git exit status {getattr(exc, 'status', None)}; output "
            "withheld because the address holds a credential"
        )
        raise RuntimeError(f"Could not clone {clean_url}: {detail}") from None
    commit_sha = cloned.head.commit.hexsha
    cloned.close()  # release the git process/pack-file handles
    return commit_sha


def _prepare_source(
    ingestion_id: UUID,
    git_url: str | None,
    local_path: str | None,
    run_directory: Path | None,
    screening: bool,
) -> tuple[str, str | None, ScreenedTree | None]:
    """The directory the run reads, the cloned commit, and the screening result."""
    commit_sha: str | None = None
    if git_url:
        repo_path = str(run_directory / "clone")
        commit_sha = _clone_repository(git_url, repo_path)
    else:
        repo_path = str(Path(local_path).resolve())
        logger.info(f"[{ingestion_id}] Using local repo path: {repo_path}")
    if not screening:
        return repo_path, commit_sha, None
    tree = _screen(repo_path, run_directory, ingestion_id, cloned=bool(git_url))
    return str(tree.root), commit_sha, tree


def _screen(
    source: str, run_directory: Path, ingestion_id: UUID, *, cloned: bool
) -> ScreenedTree:
    """#548: the copy every later stage reads. A clone is removed once the copy
    exists; a local source directory is only read. A failure of the mechanism
    itself is recorded as such and fails the run."""
    try:
        # Same directory name as the source: a crate without a name of its own
        # is called after its directory.
        name = Path(source).name or "source"
        tree = build_screened_tree(Path(source), run_directory / "screened" / name)
    except Exception:
        db_utils.record_screening(ingestion_id, screening_record.failed())
        raise
    logger.info(
        f"[{ingestion_id}] Screened {tree.screened} files; "
        f"withheld {tree.withheld_counts()}"
    )
    if cloned:
        workspace.remove(Path(source))
    return tree


def _finish_screening(
    tree: ScreenedTree | None,
    pipeline: IngestionPipeline,
    repo_id: str,
    ingestion_id: UUID,
    reused: int,
) -> None:
    """#548, before the run can be marked completed. With any withheld file,
    older vectors must be gone first (SC-002); a failure fails the run. Then
    the record is written. No tree means the run was not screened."""
    if tree is None:
        return
    if tree.withheld:
        for stale_id in db_utils.superseded_ingestion_ids_for_repo(
            repo_id, str(ingestion_id)
        ):
            pipeline._vector_store.delete_by_ingestion_id(stale_id)
    db_utils.record_screening(
        ingestion_id, screening_record.completed(tree, reused=reused)
    )


# -----------------------------
# Background ingestion worker
# -----------------------------
def _background_ingest_repo(
    ingestion_id: UUID,
    git_url: str | None,
    local_path: str | None,
    provider: str | None,
    force_full_rebuild: bool = False,
):
    """
    Clone or use local repo, build graph, persist nodes &
    relationships, and embed code artifacts.

    Issue #196: automatically incremental (FR-004) when a valid prior
    completed generation exists for this repo_id and force_full_rebuild is
    not set (FR-005a) -- otherwise every file is treated as new, exactly
    matching today's full-ingestion behavior (Required Non-Regression).
    """
    session = SessionLocal()

    run_directory = None
    screening = get_settings().SECRET_SCREENING_ENABLED
    try:
        StatusManager(session).mark_running(ingestion_id)
        logger.debug(f"[{ingestion_id}] Starting background ingestion")
        # #608: only the clone below may see the address as given.
        clean_url = strip_credentials(git_url) if git_url else None
        clean_path = strip_credentials(local_path) if local_path else None
        logger.debug(
            f"[{ingestion_id}] git_url={clean_url}, local_path={clean_path}, "
            f"provider={provider}, force_full_rebuild={force_full_rebuild}"
        )

        repo_id_url = git_url or local_path
        if not repo_id_url:
            raise ValueError("Either git_url or local_path must be provided")
        repo_id = build_repo_id(repo_id_url)
        logger.debug(f"[{ingestion_id}] repo_id = {repo_id}")
        if screening:
            db_utils.record_screening(ingestion_id, screening_record.started())

        # T020/T021/T025/R6 (#196): resolve lineage + FR-006 reuse-gate
        # identity before cloning -- repo_id is a pure function of the
        # source URL/path, no checkout needed.
        prior_generation_id, is_incremental, prior_hashes, config_matches = (
            _resolve_reuse_eligibility(
                session,
                ingestion_id,
                repo_id,
                force_full_rebuild,
                screening,
            )
        )

        # T030 (#196/R5): resolved only for a git-backed ingestion; stays
        # None for local_path (spec Non-Goals -- non-git sources are out
        # of scope for commit identity).
        # #548: clone and screened copy hold content; see core/workspace.py.
        if git_url or screening:
            run_directory = workspace.run_directory(ingestion_id)
        repo_path, commit_sha, tree = _prepare_source(
            ingestion_id, git_url, local_path, run_directory, screening
        )

        persistence = CodebaseGraphPersistence(session=session)
        report_progress = partial(
            StatusManager(session).update_embed_progress,
            ingestion_id,
        )
        stats, current_hashes, inventory = _build_and_persist_graph(
            repo_path,
            repo_id,
            ingestion_id,
            persistence,
            lambda stage: report_progress(
                {
                    "stage": stage,
                    "nodes_processed": 0,
                    "nodes_total": 0,
                    "chunks_persisted": 0,
                    "max_buffer_chunks": 0,
                    "max_buffer_bytes": 0,
                }
            ),
            withheld=tree.withheld if tree else (),
        )
        logger.info(f"[{ingestion_id}] Graph persisted: {stats}")

        # T023 (#196): classify current vs. prior file fingerprints. A
        # config mismatch collapses the eligible set to empty -- FR-006's
        # all-or-nothing gate -- rather than calling classify() at all.
        eligible_relative_paths: frozenset = frozenset()
        if is_incremental and config_matches:
            diff = classify_snapshot_diff(current_hashes, prior_hashes)
            eligible_relative_paths = diff.unchanged
            logger.info(
                f"[{ingestion_id}] Snapshot diff: {len(diff.unchanged)} unchanged, "
                f"{len(diff.changed)} changed, {len(diff.new)} new, "
                f"{len(diff.deleted)} deleted"
            )

        # --- Run embeddings via IngestionPipeline ---
        settings = get_settings()
        provider = settings.EMBEDDING_PROVIDER
        pipeline = _build_pipeline(provider)

        # #160: graph frame has ended; only bounded persisted pages feed embedding.
        chunk_count, skipped_missing = _embed_repo_artifacts(
            pipeline=pipeline,
            persistence=persistence,
            repo_id=repo_id,
            ingestion_id=str(ingestion_id),
            expected_nodes=stats["nodes"],
            provider=provider,
            settings=settings,
            report_progress=report_progress,
            eligible_relative_paths=eligible_relative_paths,
            prior_generation_id=prior_generation_id,
        )
        logger.info(
            f"[{ingestion_id}] Embedded {chunk_count} chunks "
            f"({skipped_missing} nodes had no DB record)"
        )

        # Issue #197 (ORIENT): record this generation's deterministic
        # structural facts, same "finalize this generation's metadata"
        # moment as the lineage recording below, before the terminal status
        # transition -- so structural_summary is populated before the
        # generation can ever be served as "ready".
        db_utils.record_structural_summary(ingestion_id, inventory.summary_dict())
        _finish_screening(
            tree, pipeline, repo_id, ingestion_id, len(eligible_relative_paths)
        )

        # T026/T030/T031 (#196): record whether reuse classification
        # actually ran and the resolved commit SHA, before the terminal
        # status transition.
        StatusManager(session).record_completion_lineage(
            ingestion_id,
            is_incremental=is_incremental,
            commit_sha=commit_sha,
        )
        StatusManager(session).mark_completed(ingestion_id)
        logger.info(f"✅ Repo ingestion completed: {ingestion_id}")

        # #166: this generation's graph+vectors are both confirmed complete;
        # any older ingestion_id for the same repo_id is now dead weight --
        # its document_nodes were already atomically replaced by
        # persist_graph, but its vectors survive until explicitly removed.
        # Best-effort and non-fatal: a failure here leaves stale vectors
        # (degraded recall, not incorrect data for the new generation) and
        # is not grounds to mark an otherwise-complete ingestion failed.
        try:
            stale_ids = db_utils.superseded_ingestion_ids_for_repo(
                repo_id,
                str(ingestion_id),
            )
            settings = get_settings()
            vector_store = HttpVectorStore(
                base_url=settings.VECTOR_STORE_SERVICE_URL,
            )
            for stale_id in stale_ids:
                vector_store.delete_by_ingestion_id(stale_id)
            db_utils.delete_ingestion_requests(stale_ids)
            if stale_ids:
                logger.info(
                    f"[{ingestion_id}] Cleaned up {len(stale_ids)} superseded "
                    f"generation(s) for repo {repo_id[:8]}"
                )
        except Exception:
            logger.exception(
                f"[{ingestion_id}] Superseded-generation cleanup failed for "
                f"repo {repo_id[:8]}; stale vectors may remain (retry later "
                "via DELETE /v1/repos/{repo_id} sweeping all historical ids)"
            )

    except Exception as exc:
        logger.exception(f"❌ Repo ingestion failed: {ingestion_id}")
        session.rollback()
        StatusManager(session).mark_failed(ingestion_id, error=str(exc))

    finally:
        if run_directory:
            # Never raises: a failed removal is recorded and swept later.
            workspace.remove(run_directory)
        session.close()


def _storable(address: str | None) -> str | None:
    """The address as it may be stored: without its credential (#608)."""
    return strip_credentials(address) if isinstance(address, str) else None


# -----------------------------
# POST /v1/codebase/ingest-repo
# -----------------------------
@router.post(
    "/ingest-repo",
    response_model=RepoIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def ingest_repo(
    git_url: str | None = Form(default=None),
    local_path: str | None = Form(default=None),
    provider: str | None = Form(default=None),
    force_full_rebuild: bool = Form(default=False),
) -> RepoIngestResponse:
    if not git_url and not local_path:
        raise HTTPException(
            status_code=400, detail="Must provide either git_url or local_path"
        )
    repo_id_url: str = git_url or local_path  # type: ignore[assignment]
    # #608: what is stored never holds a credential; the worker alone gets
    # the address as given, to clone with.
    try:
        metadata = {
            "git_url": _storable(git_url),
            "local_path": _storable(local_path),
            "provider": provider,
        }
    except UnreadableAddress as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    ingestion_id = uuid4()
    # Issue #30 Part 5: persist the derived display identity alongside the
    # raw source so it stays queryable; derivation lives in repo_naming.
    identity = derive_repo_identity(metadata)
    metadata.update({k: identity[k] for k in ("source_type", "name", "display_name")})
    # #166: repo_id is a pure function of the source URL/path, so it is
    # known and persisted at accept time — before any clone — independent
    # of document_nodes. This also lets delete_repo find/enumerate this
    # attempt even if the worker never writes a single graph row.
    repo_id = build_repo_id(repo_id_url)
    earlier_id = repo_id_as_given(repo_id_url)
    if earlier_id != repo_id and db_utils.list_ingestion_ids_for_repo(earlier_id):
        # Spec 026 FR-024: reported, never silently re-keyed (#609).
        logger.warning(
            f"[{ingestion_id}] Records exist under repository {earlier_id}, "
            "whose identifier was derived from an address with a credential. "
            f"They are not moved to {repo_id}; delete that repository and "
            "rotate the credential (#609)."
        )
    try:
        submit_ingestion(
            ingestion_id=ingestion_id,
            source_type="repo",
            metadata=metadata,
            target=_background_ingest_repo,
            prepare=lambda: {
                "git_url": git_url,
                "local_path": local_path,
                "provider": provider,
                "force_full_rebuild": force_full_rebuild,
            },
            repo_id=repo_id,
        )
    except AdmissionBusy as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
            headers={"Retry-After": "5"},
        ) from exc
    except RepositoryBusy as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
            headers={"Retry-After": "5"},
        ) from exc

    return RepoIngestResponse(ingestion_id=ingestion_id, status="accepted")


# -----------------------------
# GET /v1/codebase/ingest-repo/{ingestion_id}
# -----------------------------
@router.get("/ingest-repo/{ingestion_id}", response_model=RepoIngestResponse)
def get_repo_ingest_status(ingestion_id: str) -> RepoIngestResponse:
    try:
        ingestion_uuid = UUID(ingestion_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ingestion ID format")

    with SessionLocal() as session:
        request = (
            session.query(IngestionRequest)
            .filter_by(ingestion_id=ingestion_uuid)
            .first()
        )
        if not request:
            raise HTTPException(status_code=404, detail="Ingestion ID not found")

        return RepoIngestResponse(
            ingestion_id=request.ingestion_id,
            status=request.status,
            embed_progress=(request.ingestion_metadata or {}).get("embed_progress"),
        )
