"""Turns a file into pages of text and images. The only module that runs Poppler or Tesseract."""

import codecs
import os
import re
import subprocess
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

PDF_MARKER = b"%PDF-"
PDF_MARKER_WITHIN = 1024  # some scanners and mail systems put a few bytes before the marker
IMAGE_LONGEST_SIDE = 1568
OCR_DPI = 300
OCR_MAX_SIDE_PIXELS = 6000
OCR_WORKERS = 4
MAX_PAGE_IMAGES = 20
MAX_CHARACTERS = 200_000
SPARSE_BELOW_CHARACTERS = 100
TOOL_TIMEOUT_SECONDS = 120
PAGE_SIZE = re.compile(r"^Page.* size:\s*(?P<width>[\d.]+) x (?P<height>[\d.]+)", re.MULTILINE)
POINTS_PER_INCH = 72


class DocumentError(Exception):
    """The input cannot be read. The message is shown to the user as is."""


@dataclass(frozen=True)
class Page:
    """One page and up to two independent readings of it: the file's own text, and OCR."""

    number: int
    text: str
    image: bytes | None = None
    ocr_text: str | None = None

    @property
    def readings(self) -> list[str]:
        return [self.text] if self.ocr_text is None else [self.text, self.ocr_text]

    @property
    def best_text(self) -> str:
        if _is_sparse(self.text):
            return max(self.text, self.ocr_text or "", key=len)
        return self.text

    @property
    def is_unread(self) -> bool:
        return self.image is None and _is_sparse(self.best_text)


@dataclass(frozen=True)
class Document:
    pages: tuple[Page, ...]
    pdf_path: Path | None = None
    truncated: bool = False
    warnings: tuple[str, ...] = ()

    @property
    def is_plain_text(self) -> bool:
        return self.pdf_path is None

    @property
    def has_images(self) -> bool:
        return any(page.image for page in self.pages)

    @property
    def unread_pages(self) -> list[Page]:
        return [] if self.is_plain_text else [page for page in self.pages if page.is_unread]

    def without_images(self) -> "Document":
        return replace(self, pages=tuple(replace(page, image=None) for page in self.pages))


def load_file(path: Path) -> Document:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise DocumentError(f"Cannot read {path}: {error.strerror}.") from None
    is_pdf = PDF_MARKER in data[:PDF_MARKER_WITHIN]
    return _load_pdf(path.resolve()) if is_pdf else load_text(data)


def load_text(data: bytes) -> Document:
    text = _decode(data)
    if not text.strip():
        raise DocumentError("The input is empty.")
    return Document(pages=(Page(1, text[:MAX_CHARACTERS]),), truncated=len(text) > MAX_CHARACTERS)


def _decode(data: bytes) -> str:
    """UTF-16 needs its byte order mark. Windows-1252 accepts almost anything, so it is last."""
    has_utf16_mark = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    encodings = ["utf-16"] if has_utf16_mark else ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\0" not in text:
            return text
    raise DocumentError("The input is neither a PDF nor readable text.")


def add_ocr(document: Document, page_numbers: Iterable[int]) -> Document:
    """Give these pages an OCR reading, unless they already have one."""
    if document.pdf_path is None:
        return document
    requested = set(page_numbers)
    unscanned = [
        page.number for page in document.pages if page.number in requested and page.ocr_text is None
    ]
    ocr_texts, warnings = _ocr_pages(document.pdf_path, unscanned)
    pages = tuple(
        replace(page, ocr_text=ocr_texts.get(page.number, page.ocr_text)) for page in document.pages
    )
    return replace(document, pages=pages, warnings=document.warnings + warnings)


def _load_pdf(path: Path) -> Document:
    texts = _extract_page_texts(path)
    if not texts:
        raise DocumentError(f"{path.name} has no pages.")
    images = _render_pages(path)
    pages = tuple(Page(number, text, images.get(number)) for number, text in enumerate(texts, 1))
    sparse_pages = [page.number for page in pages[:MAX_PAGE_IMAGES] if _is_sparse(page.text)]
    return _limit_length(add_ocr(Document(pages, pdf_path=path), sparse_pages))


def _limit_length(document: Document) -> Document:
    characters_left = MAX_CHARACTERS
    pages: list[Page] = []
    for page in document.pages:
        ocr_text = page.ocr_text and page.ocr_text[:characters_left]
        pages.append(replace(page, text=page.text[:characters_left], ocr_text=ocr_text))
        characters_left -= len(pages[-1].best_text)
    truncated = len(pages) > MAX_PAGE_IMAGES or characters_left <= 0
    return replace(document, pages=tuple(pages), truncated=truncated)


def _is_sparse(text: str) -> bool:
    return len("".join(text.split())) < SPARSE_BELOW_CHARACTERS


def _extract_page_texts(path: Path) -> list[str]:
    output = _run_tool("pdftotext", "-layout", str(path), "-").decode("utf-8", "replace")
    return output.split("\f")[:-1]  # every page ends with a form feed


def _render_pages(path: Path) -> dict[int, bytes]:
    size, last_page = str(IMAGE_LONGEST_SIDE), str(MAX_PAGE_IMAGES)
    with tempfile.TemporaryDirectory() as folder:
        output = ("-jpeg", "-jpegopt", "quality=80", "-scale-to", size, "-l", last_page)
        _run_tool("pdftoppm", *output, str(path), f"{folder}/page")
        return {int(file.stem.split("-")[-1]): file.read_bytes() for file in Path(folder).iterdir()}


def _ocr_pages(path: Path, page_numbers: list[int]) -> tuple[dict[int, str], tuple[str, ...]]:
    """OCR is supporting evidence, so a failure is a warning and never stops the run."""

    def read(number: int) -> str | DocumentError:
        try:
            return _ocr_page(path, number)
        except DocumentError as error:
            return error

    with ThreadPoolExecutor(OCR_WORKERS) as pool:
        results = dict(zip(page_numbers, pool.map(read, page_numbers), strict=True))
    texts = {number: result for number, result in results.items() if isinstance(result, str)}
    warnings = tuple(
        f"OCR check skipped on page {number}: {result}"
        for number, result in results.items()
        if isinstance(result, DocumentError)
    )
    return texts, warnings


def _ocr_page(path: Path, number: int) -> str:
    page = str(number)
    resolution = str(_ocr_resolution(path, page))
    image = _run_tool("pdftoppm", "-r", resolution, "-gray", "-f", page, "-l", page, str(path))
    return _run_tool("tesseract", "stdin", "stdout", stdin=image).decode("utf-8", "replace")


def _ocr_resolution(path: Path, page: str) -> int:
    """Lower for a huge page, which could otherwise use up the memory."""
    details = _run_tool("pdfinfo", "-f", page, "-l", page, str(path)).decode("utf-8", "replace")
    size = PAGE_SIZE.search(details)
    if size is None:
        raise DocumentError("pdfinfo gave no page size")
    longest_side = max(float(size["width"]), float(size["height"])) / POINTS_PER_INCH
    return min(OCR_DPI, int(OCR_MAX_SIDE_PIXELS / longest_side)) or 1


def _run_tool(*command: str, stdin: bytes | None = None) -> bytes:
    # Pages are read in parallel, so each Tesseract process keeps to one thread.
    environment = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    try:
        result = subprocess.run(
            command, input=stdin, capture_output=True, timeout=TOOL_TIMEOUT_SECONDS, env=environment
        )
    except FileNotFoundError:
        raise DocumentError(f"{command[0]} is not installed. See the README.") from None
    except subprocess.TimeoutExpired:
        raise DocumentError(f"{command[0]} took too long on this file.") from None
    if result.returncode != 0:
        reason = result.stderr.decode("utf-8", "replace").strip()
        raise DocumentError(f"{command[0]} failed: {reason or 'no reason given'}")
    return result.stdout
