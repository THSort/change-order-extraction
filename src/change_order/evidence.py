"""Finds the model's quotes in the document. Quotes are compared word by word."""

import re
import unicodedata
from enum import Enum, auto

from .document import Document, Page
from .models import Citation

MIN_WORD_SHARE = 0.8

SCALES_AND_NON_DAY_UNITS = frozenset(
    "k m mm hundred thousand million billion hours week weeks month months year years".split()
)
# The rest of a line up to its next number. A unit still belongs to its figure on the next line.
REST_OF_STATEMENT = re.compile(rf"\n(?:{'|'.join(SCALES_AND_NON_DAY_UNITS)})\b|[^\d\n]*")
SPLIT_NUMBER = re.compile(r"(\d) ([.,]) ?(\d{2,3})(?!\d)")  # "4 ,744,616 .00"
THOUSANDS_SEPARATOR = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
WORD = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+")


class Match(Enum):
    CONFIRMED_TWICE = auto()
    CONFIRMED_ONCE = auto()
    PLAIN_TEXT = auto()
    PARTIAL = auto()
    NOT_FOUND = auto()


def match_quote(citation: Citation, document: Document) -> Match:
    """How well the document backs up a quote. The cited page is tried before the others."""
    if not citation.quote:
        return Match.NOT_FOUND
    pages = _pages_cited_first(citation, document)
    for page in pages:
        found = [contains(text, citation.quote) for text in page.readings]
        if any(found):
            if document.is_plain_text:
                return Match.PLAIN_TEXT
            return Match.CONFIRMED_TWICE if sum(found) == 2 else Match.CONFIRMED_ONCE
    if any(has_most_words(text, citation.quote) for page in pages for text in page.readings):
        return Match.PARTIAL
    return Match.NOT_FOUND


def _pages_cited_first(citation: Citation, document: Document) -> list[Page]:
    return sorted(document.pages, key=lambda page: page.number != citation.page)


def contains(text: str, phrase: str) -> bool:
    """True if the phrase's words appear in the text as one continuous run."""
    run = " ".join(words(phrase))
    return bool(run) and f" {run} " in f" {' '.join(words(text))} "


def words(text: str) -> list[str]:
    return WORD.findall(_clean(text))


def is_number(word: str) -> bool:
    return word[0].isdigit()


def _clean(text: str) -> str:
    """Even out case and spacing, and repair the ways extraction splits numbers."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"\s*\n\s*", "\n", re.sub(r"[^\S\n]+", " ", text))
    text = SPLIT_NUMBER.sub(r"\1\2\3", text)
    return THOUSANDS_SEPARATOR.sub("", text)


def printed_passages(citation: Citation, document: Document) -> list[str]:
    """The quoted words as the document prints them, with the signs and marks around them.

    A quote is matched by its words alone, so its own punctuation proves nothing.
    """
    text, spans = _find_quote(citation, document)
    return [text[start:end] for start, end in spans]


def printed_statements(citation: Citation, document: Document) -> list[str]:
    """The printed passages, each with the rest of its statement, which a quote can leave out.

    "Add $45" may be printed as "Add $45K". A quote that is not printed exactly is returned as is.
    """
    text, spans = _find_quote(citation, document)
    statements = []
    for start, end in spans:
        passage = text[start:end].rstrip()
        rest = REST_OF_STATEMENT.match(text, start + len(passage))
        statements.append(passage + (rest[0] if rest else ""))
    return statements or [citation.quote]


def printed_lines(citation: Citation, document: Document) -> list[str]:
    text, spans = _find_quote(citation, document)
    lines = []
    for start, end in spans:
        quoted = list(WORD.finditer(text, start, end))
        line_start = text.rfind("\n", 0, quoted[0].start()) + 1
        line_end = text.find("\n", quoted[-1].end())
        lines.append(text[line_start : line_end if line_end >= 0 else len(text)])
    return lines


def _find_quote(citation: Citation, document: Document) -> tuple[str, list[tuple[int, int]]]:
    """The first reading that prints the quote, and every place where it does."""
    wanted = words(citation.quote)
    for page in _pages_cited_first(citation, document):
        for reading in page.readings:
            text = _clean(reading)
            if spans := _find_runs(text, wanted):
                return text, spans
    return "", []


def _find_runs(text: str, wanted: list[str]) -> list[tuple[int, int]]:
    """Where the words appear in a row. Each span reaches to the words on either side."""
    if not wanted:
        return []
    found = list(WORD.finditer(text))
    printed = [word[0] for word in found]
    starts = [0, *(word.end() for word in found)]
    ends = [*(word.start() for word in found), len(text)]
    return [
        (starts[index], ends[index + len(wanted)])
        for index in range(len(found) - len(wanted) + 1)
        if printed[index : index + len(wanted)] == wanted
    ]


def has_most_words(text: str, phrase: str) -> bool:
    """Most of the plain words and every number, because one wrong digit changes the meaning."""
    wanted, available = words(phrase), set(words(text))
    numbers = {word for word in wanted if is_number(word)}
    plain_words = [word for word in wanted if not is_number(word)]
    found = sum(word in available for word in plain_words)
    return bool(plain_words) and numbers <= available and found >= MIN_WORD_SHARE * len(plain_words)
