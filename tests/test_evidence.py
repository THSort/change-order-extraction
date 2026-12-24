import time

import pytest
from conftest import TEXT, TODAY, build_extraction, pdf, plain_text

from change_order import evidence
from change_order.checks import run_checks
from change_order.evidence import Match, match_quote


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
def test_match_depends_on_both_readings(text: str, ocr: str | None, expected: Match) -> None:
    assert match_quote(build_extraction().contract_number, pdf(text, ocr)) is expected


def test_pasted_text_is_its_own_original() -> None:
    assert match_quote(build_extraction().amount, plain_text()) is Match.PLAIN_TEXT


def test_wrong_page_citation_is_still_found() -> None:
    assert match_quote(build_extraction(date={"page": 7}).date, plain_text()) is Match.PLAIN_TEXT


def test_partial_match_needs_most_words_and_every_number() -> None:
    quote = "Contract sum prior before this change: $50,000.00"
    near = build_extraction(contract_sum_before={"quote": quote}).contract_sum_before
    assert match_quote(near, plain_text()) is Match.PARTIAL
    wrong = build_extraction(
        contract_sum_before={"quote": quote.replace("50", "51")}
    ).contract_sum_before
    assert match_quote(wrong, plain_text()) is Match.NOT_FOUND


def test_long_model_text_is_checked_quickly() -> None:
    long_quote = "(" + " " * 5000 + "word " * 5000 + "_" * 20000
    extraction = build_extraction(
        amount={"quote": long_quote},
        contract_sum_before={"figure": None},
        contract_number={"quote": long_quote},
    )
    started = time.perf_counter()
    run_checks(extraction, plain_text(long_quote), TODAY)
    assert time.perf_counter() - started < 2
