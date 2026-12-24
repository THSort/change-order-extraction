"""Tests whether a piece of text states a value: a figure, an identifier or a name."""

import re
import unicodedata
from collections.abc import Iterator
from decimal import Decimal
from itertools import takewhile
from typing import NamedTuple

from .evidence import SCALES_AND_NON_DAY_UNITS, is_number, words

ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split()
)
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER_WORDS = {word: number for number, word in enumerate(ONES)} | {
    word: number for number, word in zip(range(20, 100, 10), TENS, strict=True)
}
# "forty-five", but not a part of a longer number such as "one hundred five".
NUMBER_PHRASE = re.compile(
    rf"(?<!hundred )(?<!thousand )(?<!hundred and )\b(?:(?:{'|'.join(TENS)})"
    rf"(?:[ -](?:{'|'.join(ONES[1:10])}))?|{'|'.join(ONES)})\b",
    re.IGNORECASE,
)
NO_CHANGE = re.compile(
    r"\b(?:unchanged|unaffected|none|zero|n/c|remains? the same"
    r"|no (?:\w+ ){0,2}(?:change|impact|effect|extension|increase|adjustment|cost|charge"
    r"|compensation|time|days?)"
    r"|not (?:be |been )?(?:change|changed|affected|adjusted))\b",
    re.IGNORECASE,
)
CLAUSE_END = re.compile(r";|\.(?!\d)|,(?=\s*(?:(?:and|with|but)\s+)?no\s)", re.IGNORECASE)
DAY_WORDS = frozenset(["day", "days"])
CENTS = re.compile(r"\.\d\d$")
CONTRACT_TIME_WORDS = frozenset("time schedule completion duration".split())
TIME_WORDS = DAY_WORDS | CONTRACT_TIME_WORDS
MONEY_WORDS = frozenset("sum price cost amount charge compensation value dollars".split())

IDENTIFIER_START = r"(?:(?<!\w)(?<!\w[-/])(?<!\d\.)|\bp?co-?|\bno[-.]?)"  # "CO-3" prints a 3
IDENTIFIER_END = r"(?![-/]?\w|\.\d|\s[a-z]\b)"
NUMBER_PREFIX = re.compile(r"^(?:p?co|no)[-.\s]*(?=\d)", re.IGNORECASE)
ADDRESS = re.compile(r"\s*[,(-]\s*\d+\s+\w")


class Figure(NamedTuple):
    """A printed number, all the words before it, and those between it and the next number."""

    printed: str
    before: list[str]
    after: list[str]


def supports_amount(text: str, amount: Decimal) -> bool:
    if amount == 0:
        return _states_zero(text, MONEY_WORDS, TIME_WORDS)
    return any(Decimal(figure.printed) == amount and _is_money(figure) for figure in _figures(text))


def _is_money(figure: Figure) -> bool:
    """Not a count such as "10 days". After "$45.00", though, "Days" starts another entry."""
    if figure.after[:1] == ["days"]:
        return figure.before[-1:] == ["dollars"] or bool(CENTS.search(figure.printed))
    return figure.after[:1] != ["day"]


def supports_days(text: str, days: Decimal) -> bool:
    """The figure must be counted in days, as in "20 working days" or "Days added: 20"."""
    if days == 0:
        return _states_zero(text, TIME_WORDS, MONEY_WORDS)
    return any(
        Decimal(figure.printed) == days
        and (DAY_WORDS & set(figure.after[:4]) or _is_labelled_in_days(figure))
        for figure in _figures(text)
    )


def _is_labelled_in_days(figure: Figure) -> bool:
    is_first = not any(map(is_number, figure.before))
    return is_first and bool(DAY_WORDS & set(figure.before))


def _figures(text: str) -> Iterator[Figure]:
    """Every figure that is printed in full, so "$45K" gives none."""
    printed = words(_with_digits(_spell_dollar_signs(text)))
    for index, word in enumerate(printed):
        if not is_number(word):
            continue
        after = list(takewhile(lambda word: not is_number(word), printed[index + 1 :]))
        if not SCALES_AND_NON_DAY_UNITS & set(after[:1]):
            yield Figure(word, printed[:index], after)


def _spell_dollar_signs(text: str) -> str:
    return text.replace("$", " dollars ")


def _states_zero(text: str, subject: frozenset[str], other_subject: frozenset[str]) -> bool:
    """A clause that is only about the other subject, such as the price, says nothing here."""
    for clause in CLAUSE_END.split(_spell_dollar_signs(text)):
        printed = set(words(clause))
        is_relevant = bool(subject & printed) or not other_subject & printed
        if is_relevant and (prints_zero(clause) or NO_CHANGE.search(clause)):
            return True
    return False


def prints_zero(text: str) -> bool:
    return any(word[0] == "0" and Decimal(word) == 0 for word in words(text))


def supports_identifier(quote: str, identifier: str, label: str = "") -> bool:
    """The whole printed identifier must match, so that "7" is not accepted for "7A".

    A label is a pattern that must come directly before it.
    """
    wanted = NUMBER_PREFIX.sub("", _with_digits(identifier))
    parts = re.findall(r"[^\W_]+|[^\w\s]", wanted)
    if not parts:
        return False
    printed = _with_digits(quote.replace("_", " "))
    whole = IDENTIFIER_START + r"\s*".join(map(re.escape, parts)) + IDENTIFIER_END
    return bool(re.search(label + whole, printed, re.IGNORECASE))


def _with_digits(text: str) -> str:
    """Write number words as digits, on one line: "forty-five days" becomes "45 days"."""
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    return NUMBER_PHRASE.sub(
        lambda phrase: str(sum(NUMBER_WORDS[word] for word in words(phrase[0]))), text
    )


def cuts_name_short(quote: str, name: str) -> bool:
    """True if the quote goes on after the name with more than an address or another label."""
    found = re.search(r"[\W_]+".join(words(name)), quote, re.IGNORECASE)
    if not found:
        return False
    rest = re.split(r"\n|\s{2,}", quote[found.end() :])[0]
    return bool(words(rest)) and ":" not in rest and not ADDRESS.match(rest)
