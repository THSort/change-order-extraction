"""Finds the model's quotes in the document, and tests whether a quote supports its value."""

import datetime
import re
import unicodedata
from decimal import Decimal
from enum import Enum

from .document import Document, Page
from .models import Citation

PARTIAL_WORD_SHARE = 0.8

NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
    "thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19", "twenty": "20",
}  # fmt: skip
NO_CHANGE = re.compile(
    r"\b(unchanged|unaffected|none|zero"
    r"|no (cost |time |net )?(change|impact|effect|extension|increase)"
    r"|not (be )?(change|changed|affected))\b",
    re.IGNORECASE,
)


class Match(Enum):
    CONFIRMED_TWICE = "found in the document text and by OCR"
    CONFIRMED_ONCE = "found by one of two readings"
    PASTED = "found in the pasted text"
    PARTIAL = "most of the words found"
    NOT_FOUND = "not found"


def words(text: str) -> list[str]:
    """Reduce text to comparable words, repairing the ways extraction splits numbers."""
    text = unicodedata.normalize("NFKC", text).lower().replace("_", " ")
    text = re.sub(r"(\d) ?([.,]) ?(\d{2,3})(?!\d)", r"\1\2\3", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    return re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+", text)


def contains(haystack: str, needle: str) -> bool:
    """True if the needle's words appear in the haystack as one continuous run."""
    run = " ".join(words(needle))
    return bool(run) and f" {run} " in f" {' '.join(words(haystack))} "


def find(citation: Citation, document: Document) -> Match:
    """How well the document backs up a quote. The cited page is tried before the others."""
    if not citation.quote:
        return Match.NOT_FOUND
    pages = sorted(document.pages, key=lambda page: page.number != citation.page)
    for page in pages:
        found = [contains(text, citation.quote) for text in _readings(page)]
        if any(found):
            if document.is_pasted:
                return Match.PASTED
            return Match.CONFIRMED_TWICE if sum(found) == 2 else Match.CONFIRMED_ONCE
    if any(_mostly_contains(text, citation.quote) for page in pages for text in _readings(page)):
        return Match.PARTIAL
    return Match.NOT_FOUND


def _readings(page: Page) -> list[str]:
    return [page.text] if page.ocr_text is None else [page.text, page.ocr_text]


def _mostly_contains(text: str, quote: str) -> bool:
    available = set(words(text))
    wanted = words(quote)
    numbers = [word for word in wanted if word[0].isdigit()]
    labels = [word for word in wanted if not word[0].isdigit()]
    if not labels or not available.issuperset(numbers):
        return False
    return sum(word in available for word in labels) >= PARTIAL_WORD_SHARE * len(labels)


def supports_figure(quote: str, figure: Decimal) -> bool:
    numbers = [NUMBER_WORDS.get(word, word) for word in words(quote)]
    printed = {Decimal(word) for word in numbers if word[0].isdigit()}
    return figure in printed or (figure == 0 and bool(NO_CHANGE.search(quote)))


def supports_date(quote: str, date: datetime.date) -> bool:
    found = words(quote)
    numbers = {int(word) for word in found if word.isdigit()}
    month = date.month in numbers or any(
        len(word) >= 3 and date.strftime("%B").lower().startswith(word) for word in found
    )
    return month and date.day in numbers and bool({date.year, date.year % 100} & numbers)


def supports_identifier(quote: str, identifier: str) -> bool:
    as_digits = " ".join(NUMBER_WORDS.get(word, word) for word in words(quote))
    return contains(quote, identifier) or contains(as_digits, identifier)


def supports_name(text: str, name: str) -> bool:
    available = set(words(text))
    wanted = words(name)
    return sum(word in available for word in wanted) >= PARTIAL_WORD_SHARE * len(wanted) > 0
