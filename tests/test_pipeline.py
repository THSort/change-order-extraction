import json
from pathlib import Path

import pytest
from conftest import FakeClient, clean_reply

from change_order import document
from change_order.document import Document, DocumentError, load_file
from change_order.pipeline import run_pipeline

SIGNED = Path(__file__).parent.parent / "eval" / "synthetic" / "signed.pdf"


def run() -> tuple[Document, list[str]]:
    warnings: list[str] = []
    client = FakeClient(json.dumps(clean_reply()))
    _, checked_document, _ = run_pipeline(client, "some-model", load_file(SIGNED), warnings.append)  # type: ignore[arg-type]
    return checked_document, warnings


def test_cited_pages_are_checked_by_ocr() -> None:
    checked_document, warnings = run()
    assert "Harlow Street" in (checked_document.pages[0].ocr_text or "") and not warnings


def test_a_failed_ocr_check_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(path: Path, number: int) -> str:
        raise DocumentError("tesseract failed")

    monkeypatch.setattr(document, "_ocr_page", fail)
    _, warnings = run()
    assert warnings == ["Warning: OCR check skipped on page 1: tesseract failed"]
