from decimal import Decimal

import pytest

from change_order.values import cuts_name_short, supports_amount, supports_days, supports_identifier


def test_values_must_be_in_their_quote() -> None:
    assert supports_amount("Deduct ($1,250.00)", Decimal("1250"))
    assert not supports_amount("Deduct ($1,250.00)", Decimal("125"))
    assert supports_days("Contract time is unchanged", Decimal(0))
    assert not supports_days("Contract time", Decimal(0))
    assert supports_identifier("Change Order # SIX", "6")


@pytest.mark.parametrize(
    "quote",
    ["No additional cost to the Owner", "Contract price: N/C", "At no charge", "at no cost",
     "There is no adjustment to the Contract Sum", "The sum remains the same", "0.00",
     "No additional compensation", "The price has not been changed",
     "No change in contract price or time"],
)  # fmt: skip
def test_no_change_can_be_said_in_many_ways(quote: str) -> None:
    assert supports_amount(quote, Decimal(0))


def test_no_change_must_be_about_the_right_field() -> None:
    time, price = "Add $5,000.00; no change in contract time", "No change in contract price"
    assert supports_days(time, Decimal(0))
    assert not supports_amount(time, Decimal(0))
    assert not supports_days(price, Decimal(0))
    assert not supports_amount("Add $5,000.00; 0 days", Decimal(0))
    joined = "Price is increased by $5,000.00, with no change in contract time"
    assert supports_days(joined, Decimal(0))
    assert not supports_amount(joined, Decimal(0))


@pytest.mark.parametrize(
    ("quote", "days", "expected"),
    [
        ("Contract time is increased by ( 90 ) days", 90, True),
        ("Twenty (20) additional working days", 20, True),
        ("extended by thirty days", 30, True),
        ("extended by forty-five days", 45, True),
        ("extended by forty-five days", 5, False),
        ("Days added: 10", 10, True),
        ("a 45-day extension", 45, True),
        ("extended by 2 weeks", 2, False),
        ("extended by 3 months", 3, False),
        ("extended to June 30, 2025", 30, False),
        ("extended 10 days to June 30, 2025", 30, False),
    ],
)
def test_a_number_of_days_must_be_counted_in_days(quote: str, days: int, expected: bool) -> None:
    assert supports_days(quote, Decimal(days)) is expected


@pytest.mark.parametrize(
    ("quote", "amount"),
    [("Add $45K", "45"), ("Add $1.2 million", "1.2"), ("Add Nine Hundred Dollars", "9"),
     ("Add 10 days", "10"), ("Standby at $450/day", "450")],
)  # fmt: skip
def test_an_amount_with_a_scale_or_another_unit_is_not_supported(quote: str, amount: str) -> None:
    assert not supports_amount(quote, Decimal(amount))


def test_a_written_scale_does_not_hide_the_full_figure() -> None:
    assert supports_amount("Add $1.2 million ($1,200,000.00)", Decimal("1200000"))


def test_a_clause_number_is_not_joined_to_the_next_number() -> None:
    assert supports_days("3. 15 calendar days are added", Decimal(15))


@pytest.mark.parametrize(
    ("quote", "identifier", "expected"),
    [
        ("CO No. 2R1", "2R1", True),
        ("CO-3", "3", True),
        ("Contract No:24-102.", "24-102", True),
        ("Change Order No. 12 / 34", "12/34", True),
        ("CHANGE ORDER 7A", "7", False),
        ("Contract No: 0042-B", "0042", False),
        ("Contract No: __24-102__", "24-102", True),
        ("Contract No: 24 - 102", "24-102", True),
        ("Contract No. 5 - Town Hall", "5", True),
        ("Change Order No. 1-2", "12", False),
        ("Contract No: 24-102", "24102", False),
        ("Change Order 7 A", "7", False),
        ("Change Order TWENTY-ONE", "21", True),
    ],
)
def test_an_identifier_must_be_complete(quote: str, identifier: str, expected: bool) -> None:
    assert supports_identifier(quote, identifier) is expected


@pytest.mark.parametrize(
    ("quote", "name", "is_cut_short"),
    [
        ("Project: Riverside School Phase 2", "Riverside School Phase 2", False),
        ("Project: Riverside School Phase 2", "Riverside School", True),
        ("Project: Riverside School\n12 Elm Street", "Riverside School", False),
        ("Project: Riverside School, 12 Elm Street", "Riverside School", False),
        ("Project: Riverside School Date: May 2", "Riverside School", False),
    ],
)
def test_a_name_must_not_be_cut_short(quote: str, name: str, is_cut_short: bool) -> None:
    assert cuts_name_short(quote, name) is is_cut_short
