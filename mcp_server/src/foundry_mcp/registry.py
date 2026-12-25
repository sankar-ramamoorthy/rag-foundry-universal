"""The disclosure class of every tool (spec 031 FR-030 to FR-032).

A tool with no class here is refused at the dispatch point in ``server``. A tool
that discloses a kind of data its class does not describe needs a new class, and
no existing approval gains it.
"""

from __future__ import annotations

from enum import StrEnum


class ToolClass(StrEnum):
    APPROVAL_STATUS = "approval_status"  # facts about approvals in scope
    CONTENT = "content"  # what is reached from a path the caller names
    STRUCTURE = "structure"  # repository-wide navigation of the recorded graph


TOOL_CLASSES: dict[str, ToolClass] = {
    "open_repository": ToolClass.APPROVAL_STATUS,
    "list_approved_repositories": ToolClass.APPROVAL_STATUS,
    "orient_repository": ToolClass.CONTENT,
    "find_files": ToolClass.CONTENT,
    "list_declarations": ToolClass.CONTENT,
    "read_source": ToolClass.CONTENT,
    "find_symbols": ToolClass.STRUCTURE,
    "get_relationships": ToolClass.STRUCTURE,
    "trace_symbol": ToolClass.STRUCTURE,
}
