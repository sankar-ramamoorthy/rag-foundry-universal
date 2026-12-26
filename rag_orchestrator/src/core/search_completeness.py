"""
#176: what the vector service says about a filtered search, carried downstream.

``search_status`` is the vector service's report. Only the two values below
mean a search did not finish. Their absence means no such failure was
reported, not that retrieval was complete: the index search is approximate,
retrieval is ranked and bounded, and unfiltered searches are not rechecked.
"""

from typing import Optional, Sequence

# In order of precedence when several searches served one request.
UNFINISHED_STATUSES = ("fallback_timeout", "fallback_error")


def combined_status(statuses: Sequence[Optional[str]]) -> Optional[str]:
    """An unfinished status if any search had one, else the last one reported."""
    for unfinished in UNFINISHED_STATUSES:
        if unfinished in statuses:
            return unfinished
    return statuses[-1] if statuses else None


def is_unfinished(status: Optional[str]) -> bool:
    return status in UNFINISHED_STATUSES
