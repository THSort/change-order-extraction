import datetime
from decimal import Decimal

import pytest
from conftest import TEXT, Build, pdf

from change_order import evidence
from change_order.document import Document
from change_order.evidence import Match


@pytest.mark.parametrize(
    ("page", "quote"),
    [
        ("$4 ,744,616 .00", "$4,744,616.00"),
        ("Total: __0__ Days", "0 Days"),
        ("Contract\n   Number:   24-102", "Contract Number: 24-102"),
        ("due October 31, 2019", "October 31, 2019"),
    ],
)
def test_quotes_survive_extraction_noise(page: str, quote: str) -> None:
    assert evidence.contains(page, quote)


def test_one_changed_digit_is_not_a_match() -> None:
    assert not evidence.contains("Total 164,006.00", "Total 164,000.00")


@pytest.mark.parametrize(
    ("text", "ocr", "expected"),
    [
        (TEXT, TEXT, Match.CONFIRMED_TWICE),
        (TEXT, "garbage", Match.CONFIRMED_ONCE),
        ("garbage", TEXT, Match.CONFIRMED_ONCE),
        (TEXT, None, Match.CONFIRMED_ONCE),
        ("garbage", "garbage", Match.NOT_FOUND),
    ],
)
def test_two_witnesses(build: Build, text: str, ocr: str | None, expected: Match) -> None:
    assert evidence.find(build().contract_number, pdf(text, ocr)) is expected


def test_pasted_text_is_its_own_original(build: Build, pasted: Document) -> None:
    assert evidence.find(build().amount, pasted) is Match.PASTED


def test_wrong_page_citation_is_still_found(build: Build, pasted: Document) -> None:
    assert evidence.find(build(date={"page": 7}).date, pasted) is Match.PASTED


def test_partial_match_needs_most_words_and_every_number(build: Build, pasted: Document) -> None:
    quote = "Contract sum prior before this change: $50,000.00"
    near = build(contract_sum_before={"quote": quote}).contract_sum_before
    assert evidence.find(near, pasted) is Match.PARTIAL
    wrong = build(contract_sum_before={"quote": quote.replace("50", "51")}).contract_sum_before
    assert evidence.find(wrong, pasted) is Match.NOT_FOUND


def test_values_must_be_in_their_quote() -> None:
    assert evidence.supports_figure("Deduct ($1,250.00)", Decimal("1250"))
    assert not evidence.supports_figure("Deduct ($1,250.00)", Decimal("125"))
    assert evidence.supports_figure("Contract time is unchanged", Decimal(0))
    assert not evidence.supports_figure("Contract time", Decimal(0))
    assert evidence.supports_identifier("Change Order # SIX", "6")
    assert evidence.supports_identifier("CO No. 2R1", "2R1")


@pytest.mark.parametrize("quote", ["10/14/19", "Oct. 14, 2019", "14 October 2019", "2019-10-14"])
def test_date_formats(quote: str) -> None:
    assert evidence.supports_date(quote, datetime.date(2019, 10, 14))
    assert not evidence.supports_date(quote, datetime.date(2019, 10, 15))
