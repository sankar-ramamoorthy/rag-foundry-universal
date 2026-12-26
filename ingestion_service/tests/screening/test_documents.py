"""#548 (spec 026 FR-009, FR-010, FR-017): uploaded documents are screened
before anything is chunked, embedded or stored."""

import logging
import sys
import types
from uuid import uuid4

import fitz
import pytest

from src.api.v1 import ingest
from src.core import document_screening

pytestmark = pytest.mark.unit

V = "Zq7xPlanted9"
SECRET = f"Deployment notes\n\nPASSWORD={V}\n"
CLEAN = "Deployment notes\n\nSet `PASSWORD=<your-password>`.\n"


class Harness:
    def __init__(self, monkeypatch, enabled=True):
        self.stored: list[str] = []
        self.failed: list[str] = []
        self.completed = 0
        self.records: list[dict] = []
        settings = ingest.get_settings()
        monkeypatch.setattr(settings, "SECRET_SCREENING_ENABLED", enabled)
        monkeypatch.setattr(ingest, "_build_pipeline", lambda provider: self)
        monkeypatch.setattr(ingest, "SessionLocal", lambda: self)
        monkeypatch.setattr(ingest, "StatusManager", lambda session: self)
        monkeypatch.setattr(ingest.httpx, "post", lambda *a, **k: None)
        monkeypatch.setattr(
            document_screening.db_utils,
            "record_screening",
            lambda _id, record: self.records.append(record),
        )

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def mark_running(self, _id):
        pass

    def mark_completed(self, _id):
        self.completed += 1

    def mark_failed(self, _id, *, error=None):
        self.failed.append(error)

    def run(self, *, text, **_):
        self.stored.append(text)

    def run_with_sections(self, *, source, **_):
        self.stored.append(source)

    def run_with_chunks(self, *, chunks, **_):
        self.stored.extend(chunk.content for chunk in chunks)

    def ingest(self, filename, data, content_type="text/plain", metadata=None):
        ingest.background_ingest_file(
            ingestion_id=uuid4(), file_bytes=data, filename=filename,
            content_type=content_type, metadata=metadata or {},
        )


def _pdf(text: str) -> bytes:
    document = fitz.open()
    document.new_page().insert_text((72, 72), text)
    return document.tobytes()


def _converter(result):
    class Converter:
        def convert(self, file_bytes, filename):
            if isinstance(result, Exception):
                raise result
            return result

    return Converter


class _Ocr:
    def __init__(self, text):
        self.text = text

    def extract_text(self, data):
        return self.text


CASES = ["txt", "md", "pdf", "pdf_docling", "docx", "csv", "image"]


def _submit(harness, monkeypatch, case, text):
    settings = ingest.get_settings()
    monkeypatch.setattr(settings, "DOCLING_ENABLED", case == "pdf_docling")
    monkeypatch.setattr(ingest, "DoclingConverter", _converter(text))
    monkeypatch.setattr(ingest, "get_ocr_engine", lambda name: _Ocr(text))
    if case == "pdf":
        harness.ingest("n.pdf", _pdf(text), "application/pdf")
    elif case == "pdf_docling":
        harness.ingest("n.pdf", _pdf("unused"), "application/pdf")
    elif case == "image":
        harness.ingest("n.png", b"\x89PNG", "image/png")
    else:
        harness.ingest(f"n.{case}", text.encode())


@pytest.mark.parametrize("case", CASES)
def test_a_document_with_a_credential_is_refused(monkeypatch, caplog, case):
    caplog.set_level(logging.DEBUG)
    harness = Harness(monkeypatch)
    _submit(harness, monkeypatch, case, SECRET)
    assert harness.failed == ["credential_detected"]
    assert harness.stored == [] and harness.completed == 0
    record = harness.records[-1]
    assert record["status"] == "completed_with_exclusions"
    assert record["withheld"] == {"credential_detected": 1}
    assert V not in str(harness.records) and V not in caplog.text


@pytest.mark.parametrize("case", CASES)
def test_a_clean_document_is_stored_and_recorded(monkeypatch, case):
    harness = Harness(monkeypatch)
    _submit(harness, monkeypatch, case, CLEAN)
    assert harness.failed == [] and harness.completed == 1
    assert "<your-password>" in "".join(harness.stored)
    assert [r["status"] for r in harness.records] == [
        "incomplete", "completed_without_detections",
    ]


def test_extraction_error_text_is_not_kept(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    harness = Harness(monkeypatch)
    monkeypatch.setattr(
        ingest, "DoclingConverter", _converter(ValueError(f"bad cell {V}"))
    )
    harness.ingest("n.docx", b"PK")
    assert harness.failed == ["ingestion_failed: ValueError"]
    assert V not in caplog.text
    assert harness.records[-1]["status"] == "incomplete"


def test_a_failed_conversion_of_a_pdf_still_screens_the_fallback(
    monkeypatch, caplog
):
    caplog.set_level(logging.DEBUG)
    harness = Harness(monkeypatch)
    monkeypatch.setattr(ingest.get_settings(), "DOCLING_ENABLED", True)
    monkeypatch.setattr(
        ingest, "DoclingConverter", _converter(ValueError(f"bad cell {V}"))
    )
    harness.ingest("n.pdf", _pdf(SECRET), "application/pdf")
    assert harness.failed == ["credential_detected"] and harness.stored == []
    assert V not in caplog.text


def test_a_screening_fault_fails_closed(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    harness = Harness(monkeypatch)

    def broken(text):
        raise RuntimeError(f"rule fault at {V}")

    monkeypatch.setattr(document_screening, "screen_document", broken)
    harness.ingest("n.txt", SECRET.encode())
    assert harness.failed == ["screening_failed"] and harness.stored == []
    assert harness.records[-1]["status"] == "failed"
    assert V not in caplog.text


def test_screening_off_changes_nothing(monkeypatch):
    harness = Harness(monkeypatch, enabled=False)
    harness.ingest("n.txt", SECRET.encode())
    assert harness.completed == 1 and harness.stored == [SECRET]
    assert harness.records == []


def test_document_conversion_enables_no_remote_service(monkeypatch):
    built: dict = {}

    class Options(types.SimpleNamespace):
        pass

    class Converter:
        def __init__(self, **kwargs):
            built.update(kwargs)

    class Format:
        PDF, DOCX, PPTX, XLSX, HTML, CSV = "pdf docx pptx xlsx html csv".split()

    modules = {
        "docling": {},
        "docling.datamodel": {},
        "docling.document_converter": {
            "DocumentConverter": Converter,
            "PdfFormatOption": Options,
        },
        "docling.datamodel.base_models": {"InputFormat": Format},
        "docling.datamodel.pipeline_options": {
            "PdfPipelineOptions": Options,
            "TableStructureOptions": Options,
        },
    }
    for name, attributes in modules.items():
        module = types.ModuleType(name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, module)

    from src.core.converters.docling_converter import DoclingConverter

    DoclingConverter()
    options = built["format_options"]["pdf"].pipeline_options
    assert options.enable_remote_services is False
    assert options.allow_external_plugins is False
    assert options.do_picture_description is False
    # No other format is given backend options, whose fetch flags default off.
    assert list(built["format_options"]) == ["pdf"]
