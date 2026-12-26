"""#191: the database schema a build needs, and whether a database has it.

A service that uses the database calls :func:`require_current` before it serves
anything. ``scripts/prod-refresh.sh`` runs this file directly, with the host's
Python, before it builds or deploys. So the module needs only the standard
library; SQLAlchemy is imported where a service reads the database.

The match is exact: a database behind the code, or ahead of it, is refused.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
UPGRADE = (
    "docker compose run --rm --no-deps ingestion_service uv run alembic upgrade head"
)


class SchemaMismatch(RuntimeError):
    """The database is not at the head this build needs."""


def migrations(versions: Path = VERSIONS) -> dict[str, tuple[str, ...]]:
    """Every revision with the revisions it follows, read without importing."""
    found: dict[str, tuple[str, ...]] = {}
    for path in sorted(Path(versions).glob("*.py")):
        values = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets = getattr(node, "targets", [getattr(node, "target", None)])
            for target in targets:
                if getattr(target, "id", None) in ("revision", "down_revision"):
                    values[target.id] = ast.literal_eval(node.value)
        if "revision" not in values:
            continue
        down = values.get("down_revision")
        found[values["revision"]] = (
            () if down is None else (down,) if isinstance(down, str) else tuple(down)
        )
    return found


def expected_head(versions: Path = VERSIONS) -> str:
    graph = migrations(versions)
    heads = set(graph) - {parent for parents in graph.values() for parent in parents}
    if len(heads) != 1:
        raise SchemaMismatch(
            f"expected one migration head in {versions}, found {sorted(heads)}"
        )
    return heads.pop()


def compare(current: str | None, versions: Path = VERSIONS) -> tuple[str, list[str]]:
    """``("current" | "behind" | "unknown", pending revisions, oldest first)``.

    ``unknown`` is a revision this code does not have: the database was migrated
    by newer code.
    """
    graph = migrations(versions)
    head = expected_head(versions)
    if current and current not in graph:
        return "unknown", []
    applied: set[str] = set()
    stack = [current] if current else []
    while stack:
        revision = stack.pop()
        if revision not in applied:
            applied.add(revision)
            stack.extend(graph.get(revision, ()))
    pending: list[str] = []

    def walk(revision: str) -> None:
        if revision in applied or revision in pending:
            return
        for parent in graph.get(revision, ()):
            walk(parent)
        pending.append(revision)

    walk(head)
    return ("behind", pending) if pending else ("current", [])


def database_head(engine) -> str | None:
    """The applied revision, or None for a database never migrated."""
    from sqlalchemy import text

    with engine.connect() as connection:
        table = "ingestion_service.alembic_version"
        if connection.execute(text(f"SELECT to_regclass('{table}')")).scalar() is None:
            return None
        rows = connection.execute(text(f"SELECT version_num FROM {table}")).scalars()
        return ",".join(sorted(rows)) or None


def require_current(engine, versions: Path = VERSIONS) -> None:
    """Raises :class:`SchemaMismatch` unless the database matches this build."""
    current = database_head(engine)
    state, _ = compare(current, versions)
    if state == "current":
        return
    needs = expected_head(versions)
    if state == "behind":
        raise SchemaMismatch(
            f"Database schema is at {current or 'no migration'}; this build needs "
            f"{needs}. Migrate first: {UPGRADE} "
            "(production: scripts/prod-refresh.sh --deploy --migrate)."
        )
    raise SchemaMismatch(
        f"Database schema is at {current}, which this build does not have: the "
        f"database is newer than the code (this build needs {needs}). Run matching "
        "code, or downgrade with the newer build. See the rollback notes in "
        "DOCS/deployment/production-docker-compose.md."
    )


def main(argv: list[str]) -> int:
    """``schema_version.py VERSIONS_DIR [DATABASE_HEAD]``: three lines, the
    needed head, the state and the pending revisions."""
    versions = Path(argv[0])
    current = argv[1] if len(argv) > 1 and argv[1] else None
    state, pending = compare(current, versions)
    print(expected_head(versions), state, " ".join(pending), sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
