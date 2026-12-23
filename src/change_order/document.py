"""Turns a file into pages of text and images. The only module that runs Poppler or Tesseract."""

import os
import subprocess
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

IMAGE_LONGEST_SIDE = 1568
OCR_DPI = 300
MAX_IMAGES = 20
MAX_CHARACTERS = 200_000
MIN_TEXT_CHARACTERS = 100  # a page with fewer is treated as having no text of its own
TOOL_TIMEOUT_SECONDS = 120


class DocumentError(Exception):
    """The input cannot be read. The message is shown to the user as is."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    image: bytes | None = None
    ocr_text: str | None = None  # a second, independent reading, used only for verification

    @property
    def is_unread(self) -> bool:
        return self.image is None and len("".join(self.text.split())) < MIN_TEXT_CHARACTERS


@dataclass(frozen=True)
class Document:
    pages: tuple[Page, ...]
    source: Path | None = None  # None for pasted text
    truncated: bool = False
    warnings: tuple[str, ...] = ()

    @property
    def is_pasted(self) -> bool:
        return self.source is None

    @property
    def has_images(self) -> bool:
        return any(page.image for page in self.pages)

    def without_images(self) -> "Document":
        return replace(self, pages=tuple(replace(page, image=None) for page in self.pages))


def load(path: Path) -> Document:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise DocumentError(f"Cannot read {path}: {error.strerror}.") from None
    return _load_pdf(path.resolve()) if data.startswith(b"%PDF-") else load_text(data)


def load_text(data: bytes) -> Document:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DocumentError("The input is neither a PDF nor UTF-8 text.") from None
    if not text.strip():
        raise DocumentError("The input is empty.")
    return Document(pages=(Page(1, text[:MAX_CHARACTERS]),), truncated=len(text) > MAX_CHARACTERS)


def add_ocr(document: Document, page_numbers: Iterable[int]) -> Document:
    """Give these pages a fresh OCR reading, to check quotes against."""
    if document.source is None:
        return document
    wanted = {page.number for page in document.pages} & set(page_numbers)
    readings, warnings = _ocr(document.source, sorted(wanted))
    pages = tuple(replace(p, ocr_text=readings.get(p.number)) for p in document.pages)
    return replace(document, pages=pages, warnings=document.warnings + warnings)


def _load_pdf(path: Path) -> Document:
    texts = _run("pdftotext", "-layout", str(path), "-").decode("utf-8", "replace").split("\f")
    texts = texts[:-1]  # pdftotext ends every page with a form feed
    images = _render(path)
    sparse = [n for n, text in enumerate(texts, 1) if Page(n, text).is_unread]
    readings, warnings = _ocr(path, sparse)

    pages: list[Page] = []
    budget = MAX_CHARACTERS
    for number, text in enumerate(texts, start=1):
        best = max(text, readings.get(number, ""), key=len)
        pages.append(Page(number, best[:budget], images.get(number)))
        budget -= len(pages[-1].text)
    if not pages:
        raise DocumentError(f"{path.name} has no pages.")
    truncated = len(pages) > MAX_IMAGES or budget <= 0
    return Document(tuple(pages), source=path, truncated=truncated, warnings=warnings)


def _render(path: Path) -> dict[int, bytes]:
    with tempfile.TemporaryDirectory() as folder:
        _run(
            "pdftoppm", "-jpeg", "-jpegopt", "quality=80", "-l", str(MAX_IMAGES),
            "-scale-to", str(IMAGE_LONGEST_SIDE), str(path), f"{folder}/page",
        )  # fmt: skip
        return {int(f.stem.split("-")[-1]): f.read_bytes() for f in Path(folder).iterdir()}


def _ocr(path: Path, numbers: list[int]) -> tuple[dict[int, str], tuple[str, ...]]:
    """OCR is supporting evidence, so a failure is a warning and never stops the run."""

    def read(number: int) -> str:
        page = str(number)
        image = _run("pdftoppm", "-r", str(OCR_DPI), "-gray", "-f", page, "-l", page, str(path))
        return _run("tesseract", "stdin", "stdout", stdin=image).decode("utf-8", "replace")

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(zip(numbers, pool.map(read, numbers), strict=True)), ()
    except DocumentError as error:
        return {}, (f"OCR check skipped: {error}",)


def _run(*command: str, stdin: bytes | None = None) -> bytes:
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
