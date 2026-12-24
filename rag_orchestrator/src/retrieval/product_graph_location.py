# rag_orchestrator/src/retrieval/product_graph_location.py
"""
Spec 028 (MCP-2, #578) S1: where a matched symbol is, with an honest basis.

A graph node stores one range (#412) but same-named definitions in one file
collapse into one node (Python keeps the last, Java the first), so the stored
range alone never says the definition is unique. The file's declaration
inventory (spec 013) does list every recorded occurrence, in pages. This module
scans a bounded number of inventories and turns what it saw into one of four
location states:

* `verified_range`: a COMPLETE scan of the file's recorded inventory found
  exactly one occurrence of the symbol's qualified name, and the range agrees
  with the stored one. Under `partial` coverage this means unique among the
  RECORDED declarations only.
* `multiple_occurrences`: two or more occurrences were found (a complete scan is
  not needed to know that). No single range is given. When the scan stopped
  before the inventory ended the count is a LOWER BOUND (`count_kind` is
  `at_least`), never a total; the ambiguity is kept either way.
* `range_unconfirmed`: the stored range, explicitly not a uniqueness claim: the
  scan was not performed, was cut off by a bound before the inventory ended, the
  inventory is unavailable, or the name is not in the inventory.
* `unavailable`: no range could be given. A kind established by a complete scan
  that found one occurrence is still kept (`declaration_check` is
  `one_occurrence`), because it was established independently of any span.

A later page that cannot be read (an error, a timeout) stops the scan
incomplete and keeps what the earlier valid pages established. A page that
contradicts itself or the pages before it (an inventory that says
`verified_empty` yet lists declarations or continues, or a coverage that changes
between pages) is not evidence: the file is treated as having no readable
inventory.

An incomplete scan never establishes uniqueness. A bound that is reached is
reported on each affected candidate (`declaration_check`), never as a quiet
upgrade and never by dropping a candidate. No request is made per repository
file: at most `MAX_FILES` inventories of at most `MAX_PAGES` pages each.
"""

import asyncio
from dataclasses import dataclass, field
from time import monotonic
from typing import Awaitable, Callable, Optional

from shared.declaration_navigation import DeclarationItem, DeclarationPage

from src.retrieval.product_graph import SymbolEntry

MAX_FILES = 8
MAX_PAGES = 8
PAGE_SIZE = 64  # the largest page the declaration route serves

# declaration_check values
ONE = "one_occurrence"
MANY = "multiple_occurrences"
NOT_IN_INVENTORY = "not_in_inventory"
SCAN_INCOMPLETE = "scan_incomplete"
NOT_CHECKED = "not_checked"
UNAVAILABLE = "inventory_unavailable"
MISMATCH = "range_mismatch"

FetchPage = Callable[[str, Optional[str]], Awaitable[Optional[DeclarationPage]]]


@dataclass
class Inventory:
    """What a bounded scan of one file's recorded declarations saw."""

    path: str
    coverage: Optional[str]  # partial | verified_empty | unavailable | None
    complete: bool  # the scan reached the end of the recorded inventory
    contradictory: bool = False  # a page contradicted itself or an earlier page
    occurrences: list[DeclarationItem] = field(default_factory=list)
    pages: int = 0


@dataclass(frozen=True)
class Location:
    status: str
    start_line: Optional[int]
    end_line: Optional[int]
    basis: Optional[str]
    declaration_check: str
    occurrence_count: Optional[int]
    inventory_coverage: Optional[str]
    kind: Optional[str]
    kind_basis: Optional[str]
    # `exact`: the count is the total in a complete scan. `at_least`: occurrences
    # observed so far in a scan that stopped early. None when no count is given.
    count_kind: Optional[str] = None


@dataclass
class ScanReport:
    locations: dict[str, Location]
    # Why some candidates could not be fully checked, for the envelope.
    limitations: list[str]


async def scan_inventory(
    fetch: FetchPage, path: str, *, deadline: float, max_pages: Optional[int] = None
) -> Inventory:
    """Read up to `max_pages` pages of one file's declarations. `fetch` returns
    None when the inventory cannot be read (any non-stale failure); it raises for
    a generation change, which must end the whole request. `deadline` is a
    `time.monotonic` instant; reaching it stops the scan incomplete."""
    max_pages = MAX_PAGES if max_pages is None else max_pages
    inventory = Inventory(path, None, False)
    cursor: Optional[str] = None
    while inventory.pages < max_pages:
        remaining = deadline - monotonic()
        if remaining <= 0:
            return inventory
        try:
            page = await asyncio.wait_for(fetch(path, cursor), timeout=remaining)
        except asyncio.TimeoutError:
            return inventory
        if page is None:
            if inventory.pages == 0:  # nothing was read: no inventory at all
                inventory.coverage = "unavailable"
            # A later page that cannot be read ends the scan INCOMPLETE; what
            # earlier valid pages established (two occurrences, say) stays.
            return inventory
        inventory.pages += 1
        if _contradicts(page, inventory):
            inventory.coverage = "unavailable"
            inventory.contradictory = True
            inventory.occurrences = []
            return inventory
        inventory.coverage = page.coverage
        if page.coverage == "unavailable":
            return inventory
        inventory.occurrences.extend(page.occurrences)
        if page.next_cursor is None:
            inventory.complete = True
            return inventory
        cursor = page.next_cursor
    return inventory  # the page budget ended the scan before the inventory did


def _contradicts(page: DeclarationPage, inventory: Inventory) -> bool:
    """A page that cannot be true: an empty inventory that lists or continues,
    or a coverage that differs from the pages already read."""
    if page.coverage == "verified_empty" and (page.occurrences or page.next_cursor):
        return True
    return inventory.pages > 1 and page.coverage != inventory.coverage


def _stored(entry: SymbolEntry) -> tuple[Optional[int], Optional[int]]:
    if entry.start_line is not None and entry.end_line is not None:
        return entry.start_line, entry.end_line
    return None, None


def _unverified(
    entry: SymbolEntry,
    check: str,
    coverage: Optional[str],
    count: Optional[int],
    count_kind: str = "exact",
) -> Location:
    """The stored range, said not to be a uniqueness claim; or nothing."""
    start, end = _stored(entry)
    if start is None:
        return Location(
            "unavailable", None, None, None, check, count, coverage, None, None,
            None if count is None else count_kind,
        )
    return Location(
        "range_unconfirmed",
        start,
        end,
        "stored_span",
        check,
        count,
        coverage,
        None,
        None,
        None if count is None else count_kind,
    )


def classify_location(entry: SymbolEntry, inventory: Optional[Inventory]) -> Location:
    """The location state of one candidate given its file's scan (or None when
    the file was not scanned)."""
    if inventory is None:
        return _unverified(entry, NOT_CHECKED, None, None)
    coverage = inventory.coverage
    if coverage is None:  # the time budget ended the scan before any page
        return _unverified(entry, SCAN_INCOMPLETE, None, None)
    if coverage == "unavailable":
        return _unverified(entry, UNAVAILABLE, coverage, None)
    found = [o for o in inventory.occurrences if o.qualified_name == entry.symbol_path]
    if len(found) >= 2:  # known without a complete scan
        return Location(
            "multiple_occurrences",
            None,
            None,
            None,
            MANY,
            len(found),
            coverage,
            None,
            None,
            "exact" if inventory.complete else "at_least",
        )
    if not inventory.complete:
        return _unverified(entry, SCAN_INCOMPLETE, coverage, len(found), "at_least")
    if not found:
        return _unverified(entry, NOT_IN_INVENTORY, coverage, 0)
    occurrence = found[0]
    start, end = _stored(entry)
    inv_start, inv_end = occurrence.start_line, occurrence.end_line
    inventory_span = inv_start is not None and inv_end is not None
    if start is not None and inventory_span and (start, end) != (inv_start, inv_end):
        return _unverified(entry, MISMATCH, coverage, 1)
    if start is not None:
        line_start, line_end, basis = start, end, "stored_span"
    elif inventory_span:
        line_start, line_end, basis = inv_start, inv_end, "declaration_inventory"
    else:
        return Location(
            "unavailable",
            None,
            None,
            None,
            ONE,
            1,
            coverage,
            occurrence.kind,
            "declaration_inventory",
            "exact",
        )
    return Location(
        "verified_range",
        line_start,
        line_end,
        basis,
        ONE,
        1,
        coverage,
        occurrence.kind,
        "declaration_inventory",
        "exact",
    )


async def locate_candidates(
    entries: list[SymbolEntry],
    fetch: FetchPage,
    *,
    deadline: float,
    max_files: Optional[int] = None,
    max_pages: Optional[int] = None,
) -> ScanReport:
    """Check the candidates of one page. Files are scanned in the order they
    first appear, at most `max_files` of them; the rest are `not_checked`."""
    max_files = MAX_FILES if max_files is None else max_files
    max_pages = MAX_PAGES if max_pages is None else max_pages
    paths: list[str] = []
    for entry in entries:
        if entry.path not in paths:
            paths.append(entry.path)
    scanned: dict[str, Inventory] = {}
    for path in paths[:max_files]:
        scanned[path] = await scan_inventory(
            fetch, path, deadline=deadline, max_pages=max_pages
        )
    locations = {
        e.canonical_id: classify_location(e, scanned.get(e.path)) for e in entries
    }
    limitations: list[str] = []
    unchecked = sum(
        1 for loc in locations.values() if loc.declaration_check == NOT_CHECKED
    )
    incomplete = sum(
        1 for loc in locations.values() if loc.declaration_check == SCAN_INCOMPLETE
    )
    lower_bound = sum(
        1
        for loc in locations.values()
        if loc.declaration_check == MANY and loc.count_kind == "at_least"
    )
    unavailable = sum(
        1 for loc in locations.values() if loc.declaration_check == UNAVAILABLE
    )
    if unchecked:
        limitations.append(
            f"{unchecked} candidate(s) were not checked against a declaration "
            f"inventory (at most {max_files} files per request)"
        )
    if incomplete:
        limitations.append(
            f"{incomplete} candidate(s) have an incomplete declaration scan "
            f"(at most {max_pages} pages per file or the time budget); a stored range "
            "is not a uniqueness claim"
        )
    if lower_bound:
        limitations.append(
            f"{lower_bound} candidate(s) have an occurrence count that is a lower "
            "bound: the declaration scan stopped before the inventory ended"
        )
    if unavailable:
        limitations.append(
            f"{unavailable} candidate(s) are in a file whose declaration inventory "
            "is unavailable or inconsistent"
        )
    return ScanReport(locations, limitations)
