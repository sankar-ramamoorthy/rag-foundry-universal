"""Bounded internal navigation of persisted file declaration occurrences."""

import base64
import json

from sqlalchemy import select, text

from shared.declaration_navigation import (
    INVENTORY_NOT_AVAILABLE,
    UNSUPPORTED_LANGUAGE,
)
from shared.models.document_node import DocumentNode
from src.core import source_navigation as source


def _start(cursor, repo, generation, path):
    if cursor is None:
        return 0
    if len(cursor) > 4096:
        source.invalid("Declaration cursor exceeds size limit")
    try:
        raw = base64.b64decode(
            cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True
        )
        values = json.loads(raw)
        if (
            isinstance(values, list)
            and len(values) == 5
            and values[:4] == ["declarations-v1", repo, generation, path]
            and type(values[4]) is int
            and 0 < values[4] <= 2**31 - 1
        ):
            return values[4]
    except (ValueError, UnicodeError, RecursionError):
        pass
    source.invalid("Invalid declaration cursor for this file and generation")


def read_declarations(repo, generation, path, limit=50, cursor=None, *, budget=None):
    budget = budget or source.Budget()
    repo, generation = source.validate_uuid(repo), source.validate_uuid(generation)
    source.validate_path(path)
    if type(limit) is not int or not 1 <= limit <= 64:
        source.invalid("Declaration page size must be between 1 and 64")
    start = _start(cursor, repo, generation, path)
    with source.snapshot() as session:
        identity = source.ready_generation(session, repo, generation, budget)
        file = budget.execute(
            session,
            select(
                DocumentNode.document_id,
                DocumentNode.doc_type,
                DocumentNode.occurrence_count,
                DocumentNode.occurrence_coverage,
            ).where(
                DocumentNode.repo_id == repo,
                DocumentNode.ingestion_id == generation,
                DocumentNode.canonical_id == path,
                DocumentNode.relative_path == path,
            ),
        ).one_or_none()
        if file is None:
            raise source.NavigationError(
                404, "FILE_NOT_FOUND", source.FILE_NOT_INDEXED
            )
        count = file.occurrence_count
        profile = file.occurrence_coverage
        if profile is None and count is not None:
            raise source.NavigationError(503, "INCONSISTENT_SOURCE",
                                         "Declaration coverage is missing")
        reason_code = None
        if profile is None:
            if file.doc_type in source.SOURCE_TYPES:
                reason_code = INVENTORY_NOT_AVAILABLE
                reason = "No declaration inventory is recorded for this file"
            else:
                reason_code = UNSUPPORTED_LANGUAGE
                reason = "Declaration inventories are not produced for this file type"
            profile = {"status": "unavailable", "scope": None, "reason": reason}
        if start and (count is None or start >= count):
            source.invalid("Declaration cursor exceeds file inventory")
        stop = min(start + limit, count or 0)
        entries = _read_blocks(session, budget, file.document_id, start, stop)
        token = None
        if count is not None and stop < count:
            payload = json.dumps(
                ["declarations-v1", repo, generation, path, stop], ensure_ascii=False
            ).encode()
            token = base64.urlsafe_b64encode(payload).decode().rstrip("=")
            if len(token) > 4096:
                raise source.NavigationError(
                    413, "RESPONSE_TOO_LARGE", "Declaration cursor exceeds size limit"
                )
        result = {
            **identity,
            "path": path,
            "coverage": profile["status"],
            "scope": profile["scope"],
            "reason": profile["reason"],
            "reason_code": reason_code,
            "occurrences": entries,
            "next_cursor": token,
        }
        source.serialize(result, budget)
        return result


def _read_blocks(session, budget, document_id, start, stop):
    entries = []
    if start < stop:
        first, last = start // 64, (stop - 1) // 64
        params = {"doc": document_id, "first": first, "last": last}
        bounds = " WHERE document_id=:doc AND block_no BETWEEN :first AND :last"
        table = " FROM ingestion_service.declaration_blocks"
        size = budget.execute(
            session,
            text(
                "SELECT coalesce(sum(payload_bytes), 0)" + table + bounds
            ).bindparams(**params),
        ).scalar_one()
        budget.scanned += int(size)
        if budget.scanned > source.MAX_SCAN:
            budget.exhausted()
        rows = budget.execute(
            session,
            text(
                "SELECT block_no, entries" + table + bounds + " ORDER BY block_no"
            ).bindparams(**params),
        )
        for block, items in rows:
            for index, (name, kind, owner, span) in enumerate(items, 64 * block):
                if start <= index < stop:
                    entries.append(
                        {
                            "ordinal": index,
                            "qualified_name": name,
                            "kind": kind,
                            "owner_ordinal": owner,
                            "start_line": span[0] if span else None,
                            "end_line": span[1] if span else None,
                        }
                    )
        if len(entries) != stop - start:
            raise source.NavigationError(
                503, "INCONSISTENT_SOURCE", "Incomplete declaration blocks"
            )
    return entries
