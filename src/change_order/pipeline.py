"""The steps from a loaded document to a checked and scored extraction."""

import datetime
from collections.abc import Callable

from openai import OpenAI

from . import llm
from .checks import run_checks
from .confidence import Assessment, assess
from .document import Document, add_ocr
from .models import FIELDS, RawExtraction


def run_pipeline(
    client: OpenAI, model: str, document: Document, warn: Callable[[str], None]
) -> tuple[RawExtraction, Document, Assessment]:
    """Read, verify, check and score. Also returns the document as it was checked: with OCR,
    and without images if the endpoint refused them."""
    extraction, document_as_read = llm.extract(client, model, document, warn)
    cited_pages = {getattr(extraction, field).page for field in FIELDS}
    checked_document = add_ocr(document_as_read, cited_pages)
    for warning in checked_document.warnings:
        warn(f"Warning: {warning}")
    issues = run_checks(extraction, checked_document, today=datetime.date.today())
    return extraction, checked_document, assess(extraction, checked_document, issues)
