"""#548: what a repository ingestion run does for screening, before and after
the graph is built.
"""

from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

from src.core import db_utils, workspace
from src.core.codebase.screened_tree import ScreenedTree, build_screened_tree
from src.core.pipeline import IngestionPipeline
from src.core.screening import record as screening_record

logger = logging.getLogger(__name__)


def screen(
    source: str, run_directory: Path, ingestion_id: UUID, *, cloned: bool
) -> ScreenedTree:
    """The copy every later stage reads. A clone is removed once the copy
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


def finish(
    tree: ScreenedTree | None,
    pipeline: IngestionPipeline,
    repo_id: str,
    ingestion_id: UUID,
    reused: int,
) -> None:
    """Before the run can be marked completed. With any withheld file, older
    vectors must be gone first (SC-002); a failure fails the run. Then the
    record is written. No tree means the run was not screened."""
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
