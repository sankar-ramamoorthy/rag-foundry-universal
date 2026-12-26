"""#548 (spec 026 FR-009, FR-010, FR-014): screening of one uploaded document.

Extracted text is checked before anything is chunked, embedded or stored. With
screening on, no exception text is kept or logged: it can quote the document.
"""

from __future__ import annotations

from uuid import UUID

from src.core import db_utils
from src.core.screening import record as screening_record
from src.core.screening.decision import screen_document


class DocumentRefused(Exception):
    """The message is a fixed reason code."""


class DocumentScreening:
    def __init__(self, ingestion_id: UUID, *, enabled: bool, filename: str = ""):
        self.ingestion_id = ingestion_id
        self.filename = filename
        self.enabled = enabled

    def start(self) -> None:
        if self.enabled:
            self._write(screening_record.started())

    def check(self, text: str) -> None:
        """Raises DocumentRefused unless the text may be stored."""
        if not self.enabled:
            return
        try:
            rule = screen_document(text, self.filename)
        except Exception:  # fail closed: unscreened text is never stored
            self._write(screening_record.failed())
            raise DocumentRefused("screening_failed") from None
        if rule:
            self._write(screening_record.document("credential_detected"))
            raise DocumentRefused("credential_detected")
        self._write(screening_record.document())

    def reason(self, exc: BaseException) -> str:
        """What may be stored and logged about a failure."""
        if not self.enabled:
            return str(exc)
        if isinstance(exc, DocumentRefused):
            return str(exc)
        return f"ingestion_failed: {type(exc).__name__}"

    def _write(self, record: dict) -> None:
        db_utils.record_screening(self.ingestion_id, record)
