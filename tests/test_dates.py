import datetime

import pytest

from change_order.dates import supports_date


@pytest.mark.parametrize(
    "quote",
    [
        "10/14/19",
        "Oct. 14, 2019",
        "14 October 2019",
        "2019-10-14",
        "10.14.2019",
        "14.10.19",
        "2019/10/14",
        "10 / 14 / 2019",
    ],
)
def test_date_formats(quote: str) -> None:
    assert supports_date(quote, datetime.date(2019, 10, 14))
    assert not supports_date(quote, datetime.date(2019, 10, 15))


@pytest.mark.parametrize("quote", ["2025-03-04", "2025/03/04", "March 4, 2025"])
def test_a_clear_date_has_one_reading(quote: str) -> None:
    assert supports_date(quote, datetime.date(2025, 3, 4))
    assert not supports_date(quote, datetime.date(2025, 4, 3))
    assert not supports_date(quote, datetime.date(2025, 4, 4))


def test_the_day_does_not_also_count_as_the_year() -> None:
    assert not supports_date("May 25, 2019", datetime.date(2025, 5, 25))
    assert supports_date("May 25, 25", datetime.date(2025, 5, 25))


def test_a_named_month_must_be_the_right_one() -> None:
    assert not supports_date("May 14, 2019", datetime.date(2019, 10, 14))
