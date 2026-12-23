import datetime
from typing import Any

import pytest
from conftest import TEXT, Build, block, pdf

from change_order.checks import run_checks
from change_order.document import Document, Page
from change_order.models import RawExtraction

TODAY = datetime.date(2025, 6, 1)


def codes(raw: RawExtraction, document: Document) -> set[str]:
    return {issue.code for issue in run_checks(raw, document, TODAY)}


def test_a_consistent_order_has_no_issues(build: Build, pasted: Document) -> None:
    assert codes(build(), pasted) == set()


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"is_change_order": False}, "not_a_change_order"),
        ({"has_multiple_governing_orders": True}, "several_orders"),
        ({"project_name": {"value": None}}, "missing_value"),
        ({"contract_sum_after": {"figure": "48000.00"}}, "totals_mismatch"),
        ({"contract_sum_before": {"figure": "1250.00"}, "amount": {"direction": "increase"}},
         "amount_is_contract_total"),
        ({"contract_sum_before": {"figure": "1000.00"}}, "amount_out_of_range"),
        ({"amount": {"direction": "increase"}}, "direction_conflict"),
        ({"date": {"value": "1925-03-18"}}, "date_out_of_range"),
        ({"date": {"value": "2025-09-18"}}, "date_out_of_range"),
        ({"contract_date": {"value": "2025-11-06"}}, "date_before_contract"),
        ({"schedule_impact_days": {"figure": "5000"}}, "days_out_of_range"),
        ({"contract_number": {"value": None}}, "contract_number_missed"),
        ({"contract_number": {"quote": "Bid No. 0042-B"}}, "wrong_number_label"),
    ],
)  # fmt: skip
def test_each_rule_fires(
    build: Build, pasted: Document, changes: dict[str, Any], code: str
) -> None:
    assert code in codes(build(**changes), pasted)


def test_rules_are_skipped_when_an_input_is_missing(build: Build, pasted: Document) -> None:
    raw = build(contract_sum_before={"figure": None}, contract_date={"value": None})
    assert codes(raw, pasted) == set()


def test_ambiguous_date_is_flagged_only_in_a_day_first_document(build: Build) -> None:
    raw = build(date={"value": "2025-03-04", "quote": "Date: 03/04/2025"})
    assert codes(raw, Document((Page(1, TEXT),))) == set()
    day_first = Document((Page(1, TEXT + "\nSite visit 25/02/2025"),))
    assert codes(raw, day_first) == {"date_order_unclear"}


@pytest.mark.parametrize(
    ("line", "figure", "direction", "confirmed"),
    [
        ("Time is (increased) (decreased) (unchanged) by ( 90 ) days", "90", "increase", False),
        ("Time will be (X) increased ( ) decreased by 90 days", "90", "increase", True),
        ("Time will be (X) increased ( ) decreased by 90 days", "90", "decrease", False),
        ("Contract time is: ✔ Unchanged  Increased by  Decreased by", "0", "none", True),
        ("Contract time is:  Unchanged  Increased by  Decreased by", "0", "none", False),
        ("Net increased/decreased time: __0__ Days", "0", "none", True),
        ("Twenty (20) working days are added", "20", "increase", True),
        ("Contract time is reduced by 3 days", "3", "decrease", True),
        ("Time: 3 days", "3", "increase", False),
    ],
)  # fmt: skip
def test_direction_needs_more_than_printed_options(
    build: Build, line: str, figure: str, direction: str, confirmed: bool
) -> None:
    raw = build(schedule_impact_days={"quote": line, "figure": figure, "direction": direction})
    found = codes(raw, Document((Page(1, f"{TEXT}\n{line}"),)))
    assert ("direction_unconfirmed" not in found) is confirmed


def test_matching_totals_confirm_an_unsigned_amount(build: Build, pasted: Document) -> None:
    raw = build(amount={"quote": "Deduct from the contract"})
    assert codes(raw, pasted) == set()


SIGNED = [block("owner_side", "signed"), block("contractor", "signed")]
FINAL = {"quote": "Status: Approved", "page": 1, "kind": "final"}


@pytest.mark.parametrize(
    ("status", "blocks", "statement", "expected"),
    [
        ("approved", SIGNED, None, set()),
        ("approved", [*SIGNED, block("other", "blank", required="no")], None, set()),
        ("approved", [block("owner_side", "signed"), block("contractor", "blank")], None,
         {"approval_unsupported"}),
        ("approved", [], None, {"approval_unsupported"}),
        ("approved", [], FINAL, set()),
        ("approved", [], {**FINAL, "kind": "other_order"}, {"approval_unsupported"}),
        ("pending", SIGNED, None, {"approval_contradicted"}),
        ("rejected", [], FINAL, {"approval_contradicted"}),
        ("pending", [block("owner_side", "signed", fits="no"), block("contractor", "blank")], None,
         {"signer_mismatch"}),
        ("pending", [block("owner_side", "unclear")], None, {"signature_unclear"}),
    ],
)  # fmt: skip
def test_approval(
    build: Build, status: str, blocks: list[Any], statement: Any, expected: set[str]
) -> None:
    raw = build(
        approval_status={"value": status}, signature_blocks=blocks, approval_statement=statement
    )
    assert codes(raw, pdf()) == expected


def test_a_pdf_read_without_images_cannot_settle_approval(build: Build) -> None:
    assert codes(build(), pdf(image=None)) == {"signatures_not_seen"}


def test_a_photo_page_is_not_unread_but_a_blank_page_without_image_is(build: Build) -> None:
    text_page = Page(1, TEXT, b"jpeg", TEXT)
    photo, unread = Page(2, "photo", b"jpeg"), Page(2, "", None)
    source = pdf().source
    assert codes(build(), Document((text_page, photo), source)) == set()
    assert codes(build(), Document((text_page, unread), source)) == {"page_unread"}
