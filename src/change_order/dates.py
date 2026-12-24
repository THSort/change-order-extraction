"""Tests whether a quote states a date, and whether its day and month could be swapped."""

import calendar
import datetime
import re
from typing import Literal

from .document import Document
from .evidence import words

DATE_SEPARATOR = r"\s?(?P<separator>[/.-])\s?"
NUMERIC_DATE = re.compile(
    rf"\b(?P<first>\d{{1,2}}){DATE_SEPARATOR}(?P<second>\d{{1,2}})\s?(?P=separator)\s?"
    r"(?P<year>\d{4}|\d{2})\b"
)
YEAR_FIRST_DATE = re.compile(
    rf"\b(?P<year>\d{{4}}){DATE_SEPARATOR}(?P<month>\d{{1,2}})\s?(?P=separator)\s?"
    r"(?P<day>\d{1,2})\b"
)
MONTH_NAMES = [name.lower() for name in calendar.month_name[1:]]
DateOrder = Literal["day_first", "month_first"]


def supports_date(quote: str, date: datetime.date) -> bool:
    year_first = {
        (int(found["year"]), int(found["month"]), int(found["day"]))
        for found in YEAR_FIRST_DATE.finditer(quote)
    }
    return (
        (date.year, date.month, date.day) in year_first
        or any(_can_be_read_as(date, found) for found in NUMERIC_DATE.finditer(quote))
        or _names_date(quote, date)
    )


def _can_be_read_as(date: datetime.date, printed: re.Match[str]) -> bool:
    day_and_month = {int(printed["first"]), int(printed["second"])}
    return day_and_month == {date.day, date.month} and _is_year(date, int(printed["year"]))


def _names_date(quote: str, date: datetime.date) -> bool:
    month_name = MONTH_NAMES[date.month - 1]
    names_month = any(len(word) >= 3 and month_name.startswith(word) for word in words(quote))
    numbers = [int(digits) for digits in re.findall(r"\d+", quote)]
    if not names_month or date.day not in numbers:
        return False
    numbers.remove(date.day)
    return any(_is_year(date, number) for number in numbers)


def _is_year(date: datetime.date, number: int) -> bool:
    return number in (date.year, date.year % 100)


def has_ambiguous_date(quote: str) -> bool:
    """True for a date such as 03/04/2025, which reads differently day-first and month-first."""
    printed = NUMERIC_DATE.search(quote)
    if printed is None:
        return False
    first, second = int(printed["first"]), int(printed["second"])
    return first != second and first <= 12 and second <= 12


def follows_date_order(quote: str, date: datetime.date, document: Document) -> bool:
    """Whether an ambiguous date was read in the order that the document's other dates prove.

    Without proof, month-first is expected. With proof of both orders, no reading is safe.
    """
    printed = NUMERIC_DATE.search(quote)
    if printed is None or not has_ambiguous_date(quote):
        return True
    proven = _proven_date_orders(document, printed["separator"]) or {"month_first"}
    chosen: DateOrder = "month_first" if date.month == int(printed["first"]) else "day_first"
    return proven == {chosen}


def _proven_date_orders(document: Document, separator: str) -> set[DateOrder]:
    """Only dates with the same separator are considered, because 26.05.19 may be a section."""
    orders: set[DateOrder] = set()
    for page in document.pages:
        for printed in NUMERIC_DATE.finditer(page.best_text):
            if printed["separator"] != separator:
                continue
            first, second = int(printed["first"]), int(printed["second"])
            if 1 <= second <= 12 < first <= 31:
                orders.add("day_first")
            if 1 <= first <= 12 < second <= 31:
                orders.add("month_first")
    return orders
