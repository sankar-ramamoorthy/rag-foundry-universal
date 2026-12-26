"""#176: what happened to filtered searches, for the operator.

Counts and timings only, never a query, a filter value or content. They are per
process and start again when the service does.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# Every outcome of a filtered search. "full" needed no second query.
FULL = "full"
CONFIRMED = "underfill_confirmed"  # fewer than k rows really match
RECOVERED = "underfill_recovered"  # the index had missed matching rows
TIMEOUT = "fallback_timeout"  # completeness unknown
ERROR = "fallback_error"  # completeness unknown
UNFILTERED = "unfiltered"  # not checked, and not counted here
OUTCOMES = (FULL, CONFIRMED, RECOVERED, TIMEOUT, ERROR)


class SearchStats:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._since = datetime.now(timezone.utc).isoformat()
            self._outcomes = dict.fromkeys(OUTCOMES, 0)
            self._rows_recovered = 0
            self._latency = {
                name: {"count": 0, "total": 0.0, "max": 0.0}
                for name in ("index_ms", "fallback_ms")
            }

    def record(
        self,
        outcome: str,
        *,
        k: int,
        index_rows: int,
        returned_rows: int,
        index_ms: float,
        fallback_ms: Optional[float] = None,
        filter_keys: "list[str]",
        error: Optional[str] = None,
    ) -> None:
        with self._lock:
            self._outcomes[outcome] += 1
            self._add("index_ms", index_ms)
            if fallback_ms is not None:
                self._add("fallback_ms", fallback_ms)
            if outcome == RECOVERED:
                self._rows_recovered += returned_rows - index_rows
        if outcome == FULL:
            return
        # A confirmed underfill is ordinary for a small repository.
        level = logging.INFO if outcome == CONFIRMED else logging.WARNING
        logger.log(
            level,
            "search_fallback outcome=%s k=%d index_rows=%d returned_rows=%d "
            "index_ms=%.1f fallback_ms=%.1f filter_keys=%s error=%s",
            outcome,
            k,
            index_rows,
            returned_rows,
            index_ms,
            fallback_ms or 0.0,
            ",".join(filter_keys),
            error or "-",
        )

    def _add(self, name: str, value: float) -> None:
        entry = self._latency[name]
        entry["count"] += 1
        entry["total"] += value
        entry["max"] = max(entry["max"], value)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            searches = sum(self._outcomes.values())
            return {
                "since": self._since,
                "filtered_searches": searches,
                "fallbacks": searches - self._outcomes[FULL],
                "outcomes": dict(self._outcomes),
                "rows_recovered": self._rows_recovered,
                **{name: dict(entry) for name, entry in self._latency.items()},
            }


STATS = SearchStats()
