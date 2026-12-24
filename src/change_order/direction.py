"""Works out from the print alone whether a change is an increase or a decrease.

The answer is compared with the model's, so it must not depend on it. None means that the
print does not settle the question, for example "(increased) (decreased)" with no visible tick.
"""

import re
from decimal import Decimal

from .approval import REJECTION_WORDING
from .choices import Options, named_options, ticked_option
from .document import Document
from .evidence import is_number, printed_passages, words
from .models import ChangeReading, Direction
from .values import CONTRACT_TIME_WORDS, prints_zero, supports_days

DIRECTION_WORDS: Options[Direction] = {
    "increase": frozenset(
        "add added adds addition additions additional additive increase increased increases "
        "extend extended extends extension".split()
    ),
    "decrease": frozenset(
        "deduct deducted deduction deductions deductive credit credits savings "
        "decrease decreased decreases reduce reduced reduces reduction".split()
    ),
    "none": frozenset(["unchanged"]),
}
MIN_SHARED_WORDS = 3

NUMBER = r"(?P<number>\d[\d,]*(?:\.\d+)?)"
MINUS = r"[-\u2212\u2013]"
MINUS_FIGURE = re.compile(
    rf"(?:(?<![\w-]){MINUS}\$?"  # a dash against the figure, not one between words
    rf"|[:=$(]\s*{MINUS}\s*\$?\s*){NUMBER}"
)
BRACKETED_FIGURE = re.compile(rf"\(\s*\$?\s*{NUMBER}")
PLUS_FIGURE = re.compile(rf"\+\s*\$?\s*{NUMBER}")
# "Nine Hundred Dollars and 00/100 ($900.00)" only repeats the amount in brackets.
BRACKET_AFTER_WRITTEN_AMOUNT = re.compile(
    r"(?P<written>\b(?:dollars|cents|hundred|thousand|million|\d\d/100)[\s,]*)\(", re.IGNORECASE
)
DIRECTION_NAMES = "|".join(sorted(frozenset().union(*DIRECTION_WORDS.values())))
NEGATED_CHANGE = re.compile(
    r"\b(?:not(?! to exceed)|never|cannot|without|no(?![.:#]|\s*#?\S*\d))\b"
    rf"(?:[^\w.;:]+\w+){{0,3}}?[^\w.;:]+(?:{DIRECTION_NAMES})\b",
    re.IGNORECASE,
)


def printed_amount_direction(reading: ChangeReading, document: Document) -> Direction | None:
    passages = [
        BRACKET_AFTER_WRITTEN_AMOUNT.sub(r"\g<written>", passage)
        for passage in printed_passages(reading, document)
    ]
    return _printed_direction(reading, document, passages, (MINUS_FIGURE, BRACKETED_FIGURE))


def printed_days_direction(reading: ChangeReading, document: Document) -> Direction | None:
    """Brackets around days, as in "by ( 90 ) days", are not a minus sign."""
    passages = printed_passages(reading, document)
    return _printed_direction(reading, document, passages, (MINUS_FIGURE,))


def is_zero_stated(reading: ChangeReading, document: Document) -> bool:
    """A zero is stated by the digit, or by wording that is not just an unticked option."""
    option_lines = _option_lines(reading, document, printed_passages(reading, document))
    return (
        prints_zero(reading.quote) or not option_lines or _ticked_direction(option_lines) == "none"
    )


def prints_time_change(line: str) -> bool:
    figures = {Decimal(word) for word in words(line) if is_number(word)}
    return (
        bool(CONTRACT_TIME_WORDS & set(words(line)))
        and bool(named_options(line, DIRECTION_WORDS) - {"none"})
        and any(figure and supports_days(line, figure) for figure in figures)
    )


def _printed_direction(
    reading: ChangeReading,
    document: Document,
    passages: list[str],
    negative_figures: tuple[re.Pattern[str], ...],
) -> Direction | None:
    """Wording and sign must not disagree, because forms often keep a fixed "increased by"."""
    if any(NEGATED_CHANGE.search(text) or REJECTION_WORDING.search(text) for text in passages):
        return None
    shown = {_worded_direction(reading, document, passages)}
    if any(_prints_figure(pattern, reading, passages) for pattern in negative_figures):
        shown.add("decrease")
    if _prints_figure(PLUS_FIGURE, reading, passages):
        shown.add("increase")
    shown.discard(None)
    return shown.pop() if len(shown) == 1 else None


def _worded_direction(
    reading: ChangeReading, document: Document, passages: list[str]
) -> Direction | None:
    option_lines = _option_lines(reading, document, passages)
    if option_lines:
        return _ticked_direction(option_lines)
    named = {name for text in passages for name in named_options(text, DIRECTION_WORDS)}
    return named.pop() if len(named) == 1 else None


def _prints_figure(pattern: re.Pattern[str], reading: ChangeReading, passages: list[str]) -> bool:
    printed = [found["number"] for text in passages for found in pattern.finditer(text)]
    figure = Decimal(reading.figure or 0)
    return any(Decimal(number.replace(",", "")) == figure for number in printed)


def _option_lines(reading: ChangeReading, document: Document, passages: list[str]) -> list[str]:
    """Lines that belong to the quote and print two or more competing directions."""
    quoted = set(words(reading.quote))
    cited_lines = [
        line
        for page in document.pages
        if page.number == reading.page
        for line in page.best_text.splitlines()
        if len(quoted & set(words(line))) >= min(MIN_SHARED_WORDS, len(quoted))
    ]
    lines = [*passages, *cited_lines]
    return [line for line in lines if len(named_options(line, DIRECTION_WORDS)) > 1]


def _ticked_direction(option_lines: list[str]) -> Direction | None:
    ticked = {ticked_option(line, DIRECTION_WORDS) for line in option_lines} - {None}
    return ticked.pop() if len(ticked) == 1 else None
