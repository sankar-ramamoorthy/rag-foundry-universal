"""Spec 028 (#578) S1 (T022): location states from a bounded declaration scan.
Acceptance A5 and A6: an incomplete scan never proves uniqueness."""

import asyncio
from time import monotonic

import pytest
from shared.declaration_navigation import DeclarationItem, DeclarationPage

from src.retrieval import product_graph_location as loc
from src.retrieval.product_graph import SymbolEntry

pytestmark = pytest.mark.unit
REPO = "00000000-0000-4000-8000-000000000001"
GEN = "00000000-0000-4000-8000-000000000002"


def entry(path="a.py", symbol="A.m", start=9, end=10):
    return SymbolEntry(f"{path}#{symbol}", path, symbol, start, end)


def item(ordinal, name, start=None, end=None, kind="method", owner=None):
    return DeclarationItem(
        ordinal=ordinal,
        qualified_name=name,
        kind=kind,
        owner_ordinal=owner,
        start_line=start,
        end_line=end,
    )


def page(path, items, *, coverage="partial", next_cursor=None):
    return DeclarationPage(
        repo_id=REPO,
        generation_id=GEN,
        commit_sha=None,
        path=path,
        coverage=coverage,
        scope="file",
        reason="fixture",
        occurrences=items,
        next_cursor=next_cursor,
    )


class Inventory:
    """A scripted inventory: pages of declarations per path; counts the calls."""

    def __init__(self, files):
        self.files = files  # path -> list of pages (list of items) or "unavailable"
        self.calls = []

    async def fetch(self, path, cursor):
        self.calls.append((path, cursor))
        spec = self.files.get(path)
        if spec is None:
            return None
        if spec == "unavailable":
            return page(path, [], coverage="unavailable")
        index = int(cursor or 0)
        items = spec[index]
        more = str(index + 1) if index + 1 < len(spec) else None
        return page(path, items, next_cursor=more)


def deadline():
    return monotonic() + 30


def run(coro):
    return asyncio.run(coro)


def locate(entries, files, **kw):
    inv = Inventory(files)
    report = run(loc.locate_candidates(entries, inv.fetch, deadline=deadline(), **kw))
    return report, inv


def test_one_occurrence_in_a_complete_scan_is_a_verified_range():
    report, _ = locate(
        [entry()], {"a.py": [[item(1, "A", 1, 20, "class"), item(2, "A.m", 9, 10)]]}
    )
    got = report.locations["a.py#A.m"]
    assert got.status == "verified_range"
    assert (got.start_line, got.end_line, got.basis) == (9, 10, "stored_span")
    assert (got.declaration_check, got.occurrence_count) == ("one_occurrence", 1)
    assert (got.kind, got.kind_basis) == ("method", "declaration_inventory")
    assert got.inventory_coverage == "partial"
    assert report.limitations == []


def test_two_occurrences_are_multiple_and_give_no_single_range():
    """The Python overload case: the graph node kept the last definition."""
    report, _ = locate(
        [entry()], {"a.py": [[item(1, "A.m", 6, 7), item(2, "A.m", 9, 10)]]}
    )
    got = report.locations["a.py#A.m"]
    assert got.status == "multiple_occurrences"
    assert (got.start_line, got.end_line, got.basis) == (None, None, None)
    assert got.occurrence_count == 2 and got.kind is None


def test_multiple_occurrences_are_known_without_a_complete_scan():
    pages = [[item(1, "A.m", 6, 7)], [item(2, "A.m", 9, 10)], [item(3, "Z", 1, 2)]]
    report, inv = locate([entry()], {"a.py": pages}, max_pages=2)
    got = report.locations["a.py#A.m"]
    assert got.status == "multiple_occurrences" and got.occurrence_count == 2
    assert len(inv.calls) == 2  # the budget held


def test_a_definition_beyond_the_page_budget_is_not_verified():
    """A6: one occurrence on page 1, the second on a page the budget never
    reaches. The answer must not claim uniqueness."""
    pages = [[item(1, "A.m", 9, 10)]] + [[item(i, f"X{i}")] for i in range(2, 9)]
    pages.append([item(99, "A.m", 40, 41)])  # page 9
    report, inv = locate([entry()], {"a.py": pages}, max_pages=8)
    got = report.locations["a.py#A.m"]
    assert got.status == "range_unconfirmed"
    assert got.declaration_check == "scan_incomplete" and got.occurrence_count == 1
    assert (got.start_line, got.end_line, got.basis) == (9, 10, "stored_span")
    assert got.kind is None
    assert len(inv.calls) == 8
    assert any("incomplete declaration scan" in text for text in report.limitations)


def test_a_scan_that_ends_exactly_at_the_budget_is_complete():
    """A6: the eighth page is the last, so the scan reached the end."""
    pages = [[item(i, f"X{i}")] for i in range(1, 8)] + [[item(8, "A.m", 9, 10)]]
    report, inv = locate([entry()], {"a.py": pages}, max_pages=8)
    assert report.locations["a.py#A.m"].status == "verified_range"
    assert len(inv.calls) == 8


def test_a_name_missing_from_a_complete_inventory_is_not_verified():
    """The nested-method case: the graph keys it `Inner.deep`; an inventory
    that names it differently does not confirm it."""
    report, _ = locate(
        [entry(symbol="Inner.deep")], {"a.py": [[item(1, "Outer.Inner.deep", 9, 10)]]}
    )
    got = report.locations["a.py#Inner.deep"]
    assert got.status == "range_unconfirmed"
    assert (got.declaration_check, got.occurrence_count) == ("not_in_inventory", 0)


def test_unavailable_inventory_keeps_the_stored_range_unconfirmed():
    report, _ = locate([entry()], {"a.py": "unavailable"})
    got = report.locations["a.py#A.m"]
    assert (got.status, got.declaration_check) == (
        "range_unconfirmed",
        "inventory_unavailable",
    )
    assert got.inventory_coverage == "unavailable"


def test_an_unreadable_inventory_is_unavailable_not_empty():
    report, _ = locate([entry()], {})  # fetch returns None for this path
    assert report.locations["a.py#A.m"].declaration_check == "inventory_unavailable"


def test_no_stored_range_and_nothing_verified_is_unavailable():
    report, _ = locate([entry(start=None, end=None)], {"a.py": "unavailable"})
    got = report.locations["a.py#A.m"]
    assert got.status == "unavailable" and got.start_line is None


def test_a_verified_range_may_come_from_the_inventory_when_none_is_stored():
    report, _ = locate(
        [entry(start=None, end=None)], {"a.py": [[item(1, "A.m", 9, 10)]]}
    )
    got = report.locations["a.py#A.m"]
    assert (got.status, got.basis) == ("verified_range", "declaration_inventory")
    assert (got.start_line, got.end_line) == (9, 10)


def test_a_stored_range_that_disagrees_with_the_inventory_is_not_verified():
    report, _ = locate([entry()], {"a.py": [[item(1, "A.m", 30, 40)]]})
    got = report.locations["a.py#A.m"]
    assert (got.status, got.declaration_check) == (
        "range_unconfirmed",
        "range_mismatch",
    )


def test_a_verified_empty_inventory_does_not_verify_a_symbol():
    report, _ = locate([entry()], {"a.py": [[]]})
    got = report.locations["a.py#A.m"]
    assert got.status == "range_unconfirmed"
    assert got.declaration_check == "not_in_inventory"


def test_files_beyond_the_file_budget_are_not_checked_and_not_dropped():
    entries = [entry(path=f"f{i}.py") for i in range(5)]
    files = {f"f{i}.py": [[item(1, "A.m", 9, 10)]] for i in range(5)}
    report, inv = locate(entries, files, max_files=3)
    assert len(report.locations) == 5  # every candidate is kept
    states = [report.locations[e.canonical_id].declaration_check for e in entries]
    assert states == ["one_occurrence"] * 3 + ["not_checked"] * 2
    assert {p for p, _ in inv.calls} == {"f0.py", "f1.py", "f2.py"}
    unchecked = report.locations[entries[4].canonical_id]
    assert unchecked.status == "range_unconfirmed" and unchecked.kind is None
    assert any("not checked" in text for text in report.limitations)


def test_two_candidates_in_one_file_share_one_scan():
    entries = [entry(symbol="A.m"), entry(symbol="B.n", start=20, end=22)]
    files = {"a.py": [[item(1, "A.m", 9, 10), item(2, "B.n", 20, 22)]]}
    report, inv = locate(entries, files)
    assert len(inv.calls) == 1
    assert {v.status for v in report.locations.values()} == {"verified_range"}


def test_the_time_budget_stops_a_scan_incomplete():
    class Slow(Inventory):
        async def fetch(self, path, cursor):
            await asyncio.sleep(0.5)
            return await super().fetch(path, cursor)

    inv = Slow({"a.py": [[item(1, "A.m", 9, 10)]]})
    report = run(
        loc.locate_candidates([entry()], inv.fetch, deadline=monotonic() + 0.05)
    )
    got = report.locations["a.py#A.m"]
    assert (
        got.status == "range_unconfirmed" and got.declaration_check != "one_occurrence"
    )


def test_a_generation_change_propagates_and_is_not_swallowed():
    class Changed(Exception):
        pass

    async def fetch(path, cursor):
        raise Changed()

    with pytest.raises(Changed):
        run(loc.locate_candidates([entry()], fetch, deadline=deadline()))


# --- S1 review: observed counts, contradictions, kind without a span --------------


class Scripted:
    """Pages exactly as given (coverage and cursors included)."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = 0

    async def fetch(self, path, cursor):
        self.calls += 1
        return self.pages[int(cursor or 0)]


def locate_pages(entries, pages, **kw):
    inv = Scripted(pages)
    return run(loc.locate_candidates(entries, inv.fetch, deadline=deadline(), **kw))


def test_two_matches_then_a_page_limit_is_a_lower_bound_not_a_total():
    """Finding 2: ambiguity is kept, but the count is not presented as complete."""
    first = page(
        "a.py",
        [item(1, "A.m", 3, 4), item(2, "A.m", 9, 10)],
        next_cursor="1",
    )
    report = locate_pages(
        [entry()], [first, page("a.py", [item(3, "A.m", 20, 21)])], max_pages=1
    )
    got = report.locations["a.py#A.m"]
    assert got.status == "multiple_occurrences" and got.start_line is None
    assert got.occurrence_count == 2 and got.count_kind == "at_least"
    assert any("lower bound" in x for x in report.limitations)


def test_a_complete_scan_gives_an_exact_count():
    report = locate_pages(
        [entry()],
        [page("a.py", [item(1, "A.m", 3, 4), item(2, "A.m", 9, 10)])],
    )
    got = report.locations["a.py#A.m"]
    assert (got.occurrence_count, got.count_kind) == (2, "exact")
    assert not report.limitations


def test_a_scan_that_stopped_early_with_one_seen_is_still_a_lower_bound():
    first = page("a.py", [item(1, "A.m", 9, 10)], next_cursor="1")
    report = locate_pages([entry()], [first, page("a.py", [])], max_pages=1)
    got = report.locations["a.py#A.m"]
    assert (
        got.declaration_check == "scan_incomplete" and got.status == "range_unconfirmed"
    )
    assert (got.occurrence_count, got.count_kind) == (1, "at_least")


def test_no_count_has_no_kind():
    report, _ = locate([entry()], {"a.py": "unavailable"})
    got = report.locations["a.py#A.m"]
    assert got.occurrence_count is None and got.count_kind is None
    unchecked, _ = locate([entry()], {}, max_files=0)
    assert unchecked.locations["a.py#A.m"].count_kind is None


@pytest.mark.parametrize(
    "bad",
    [
        page("a.py", [item(1, "A.m", 9, 10)], coverage="verified_empty"),
        page("a.py", [], coverage="verified_empty", next_cursor="1"),
    ],
)
def test_a_verified_empty_inventory_that_lists_or_continues_is_not_evidence(bad):
    """Finding 4: it must not produce a verified range or a kind."""
    report = locate_pages([entry()], [bad])
    got = report.locations["a.py#A.m"]
    assert got.status == "range_unconfirmed" and got.basis == "stored_span"
    assert got.declaration_check == "inventory_unavailable"
    assert got.kind is None and got.occurrence_count is None
    assert any("unavailable or inconsistent" in x for x in report.limitations)


def test_coverage_that_changes_between_pages_is_not_evidence():
    first = page("a.py", [item(1, "A.m", 9, 10)], next_cursor="1")
    second = page("a.py", [], coverage="verified_empty")
    got = locate_pages([entry()], [first, second]).locations["a.py#A.m"]
    assert got.declaration_check == "inventory_unavailable" and got.kind is None


def test_a_kind_without_a_span_is_kept():
    """Finding 3: the kind was established by a complete scan of one occurrence;
    only the range is missing."""
    bare = SymbolEntry("a.py#A.m", "a.py", "A.m", None, None)
    got = locate_pages(
        [bare], [page("a.py", [item(1, "A.m", None, None, "method")])]
    ).locations["a.py#A.m"]
    assert got.status == "unavailable" and got.start_line is None
    assert (got.declaration_check, got.occurrence_count, got.count_kind) == (
        "one_occurrence",
        1,
        "exact",
    )
    assert (got.kind, got.kind_basis) == ("method", "declaration_inventory")


# --- S1 follow-up: a later page that cannot be read keeps what was established -------


class FailsAfterFirst:
    """Serves the first page, then fails the way `outcome` says."""

    def __init__(self, first, outcome):
        self.first, self.outcome, self.calls = first, outcome, 0

    async def fetch(self, path, cursor):
        self.calls += 1
        if cursor is None:
            return self.first
        if self.outcome == "none":  # an HTTP error or unreadable body
            return None
        if self.outcome == "timeout":
            await asyncio.sleep(60)
        raise AssertionError(self.outcome)


def first_page_with_two_matches():
    others = [item(i, f"Other.m{i}", i, i) for i in range(3, 65)]
    return page(
        "a.py",
        [item(1, "A.m", 3, 4), item(2, "A.m", 9, 10), *others],
        next_cursor="1",
    )


@pytest.mark.parametrize("outcome", ["none", "timeout"])
def test_a_later_page_failure_keeps_an_established_ambiguity(outcome):
    inv = FailsAfterFirst(first_page_with_two_matches(), outcome)
    soon = monotonic() + (0.3 if outcome == "timeout" else 30)
    report = run(loc.locate_candidates([entry()], inv.fetch, deadline=soon))
    got = report.locations["a.py#A.m"]
    assert got.status == "multiple_occurrences" and got.start_line is None
    assert (got.occurrence_count, got.count_kind) == (2, "at_least")
    assert got.inventory_coverage == "partial"
    assert any("lower bound" in x for x in report.limitations)
    assert inv.calls == 2


def test_a_later_page_failure_with_one_match_is_incomplete_not_unavailable():
    first = page("a.py", [item(1, "A.m", 9, 10)], next_cursor="1")
    inv = FailsAfterFirst(first, "none")
    got = run(
        loc.locate_candidates([entry()], inv.fetch, deadline=deadline())
    ).locations["a.py#A.m"]
    assert got.declaration_check == "scan_incomplete"
    assert got.status == "range_unconfirmed" and got.inventory_coverage == "partial"
    assert (got.occurrence_count, got.count_kind) == (1, "at_least")


def test_a_first_page_failure_is_still_no_inventory():
    inv = FailsAfterFirst(None, "none")
    got = run(
        loc.locate_candidates([entry()], inv.fetch, deadline=deadline())
    ).locations["a.py#A.m"]
    assert got.declaration_check == "inventory_unavailable"
    assert got.occurrence_count is None


def test_contradiction_and_turnover_on_a_later_page_are_unchanged():
    # a later page that contradicts the first still discards the inventory
    first = first_page_with_two_matches()
    inv = Scripted([first, page("a.py", [], coverage="verified_empty")])
    got = run(
        loc.locate_candidates([entry()], inv.fetch, deadline=deadline())
    ).locations["a.py#A.m"]
    assert got.declaration_check == "inventory_unavailable" and got.kind is None

    # a generation change on a later page still ends the whole request
    class Turnover(Exception):
        pass

    async def fetch(path, cursor):
        if cursor is None:
            return first
        raise Turnover

    with pytest.raises(Turnover):
        run(loc.locate_candidates([entry()], fetch, deadline=deadline()))
