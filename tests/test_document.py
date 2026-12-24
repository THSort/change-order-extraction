"""Runs the real Poppler and Tesseract on the invented PDFs."""

from pathlib import Path

import pytest
from conftest import build_extraction
from reportlab.pdfgen.canvas import Canvas

from change_order import document
from change_order.document import Document, DocumentError, Page, add_ocr, load_file, load_text
from change_order.evidence import Match, match_quote

SYNTHETIC = Path(__file__).parent.parent / "eval" / "synthetic"
CITATION = build_extraction(contract_number={"quote": "Harlow Street Pump Station"}).contract_number


def test_a_pdf_page_has_its_own_text_an_image_and_ocr_on_request() -> None:
    loaded = load_file(SYNTHETIC / "signed.pdf")
    page = loaded.pages[0]
    assert "Harlow Street" in page.text and page.image and page.ocr_text is None
    assert match_quote(CITATION, loaded) is Match.CONFIRMED_ONCE
    assert match_quote(CITATION, add_ocr(loaded, {0, 1, 99})) is Match.CONFIRMED_TWICE


def test_a_scan_is_read_by_ocr_and_counts_as_one_reading() -> None:
    scan = load_file(SYNTHETIC / "signed-scan.pdf")
    page = scan.pages[0]
    assert "Harlow Street" in page.best_text and "Harlow Street" not in page.text
    assert match_quote(CITATION, add_ocr(scan, {1})) is Match.CONFIRMED_ONCE


def test_a_pdf_may_start_with_a_few_stray_bytes(tmp_path: Path) -> None:
    path = tmp_path / "stray.pdf"
    path.write_bytes(b"\n" + (SYNTHETIC / "signed.pdf").read_bytes())
    assert "Harlow Street" in load_file(path).pages[0].text


def test_a_failed_ocr_page_is_a_warning_and_keeps_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_on_page_two(path: Path, number: int) -> str:
        if number == 2:
            raise DocumentError("tesseract failed")
        return "ocr"

    monkeypatch.setattr(document, "_ocr_page", fail_on_page_two)
    two_pages = Document((Page(1, "one"), Page(2, "two")), pdf_path=Path("x.pdf"))
    result = add_ocr(two_pages, {1, 2})
    assert [page.ocr_text for page in result.pages] == ["ocr", None]
    assert len(result.warnings) == 1 and "page 2" in result.warnings[0]


def test_long_input_is_cut_and_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(document, "MAX_CHARACTERS", 50)
    assert load_text(b"x" * 50).truncated is False
    assert load_text(b"x" * 51).truncated is True
    long_pdf = load_file(SYNTHETIC / "signed.pdf")
    assert long_pdf.truncated and len(long_pdf.pages[0].text) == 50


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_pasted_text_may_use_common_encodings(encoding: str) -> None:
    text = "Caf\u00e9 \u2013 Phase 2"
    assert load_text(text.encode(encoding)).pages[0].text == text


def test_ocr_of_a_huge_page_is_kept_to_a_safe_size(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    images: list[bytes] = []
    run_tool = document._run_tool

    def fake_tool(*command: str, stdin: bytes | None = None) -> bytes:
        if command[0] == "tesseract":
            images.append(stdin or b"")
            return b"ocr"
        return run_tool(*command, stdin=stdin)

    monkeypatch.setattr(document, "_run_tool", fake_tool)
    letter_page = SYNTHETIC / "signed.pdf"
    huge_page = tmp_path / "huge.pdf"
    canvas = Canvas(str(huge_page), pagesize=(7200, 7200))
    canvas.showPage()
    canvas.save()
    for path in (letter_page, huge_page):
        document._ocr_page(path, 1)
    sizes = [tuple(map(int, image.split(maxsplit=3)[1:3])) for image in images]
    assert sizes == [
        (2550, 3300),
        (document.OCR_MAX_SIDE_PIXELS, document.OCR_MAX_SIDE_PIXELS),
    ]


def test_unreadable_input_is_refused(tmp_path: Path) -> None:
    for content in (b"\x89PNG\x00\x01", b"\x81", b"", b"%PDF-1.7 broken"):
        path = tmp_path / "bad"
        path.write_bytes(content)
        with pytest.raises(DocumentError):
            load_file(path)


def test_pages_beyond_the_image_limit_mark_the_document_as_cut(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(document, "MAX_PAGE_IMAGES", 1)
    path = tmp_path / "two-pages.pdf"
    canvas = Canvas(str(path))
    for _ in range(2):
        canvas.drawString(72, 700, "A typed line that is long enough to need no OCR. " * 3)
        canvas.showPage()
    canvas.save()
    loaded = load_file(path)
    assert loaded.truncated and [bool(page.image) for page in loaded.pages] == [True, False]
