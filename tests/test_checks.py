from typing import Any

import pytest
from conftest import TEXT, TODAY, build_extraction, pdf, plain_text, signature_block

from change_order.checks import run_checks
from change_order.choices import has_box
from change_order.document import Document, Page
from change_order.models import RawExtraction


def codes(extraction: RawExtraction, document: Document) -> set[str]:
    return {issue.code for issue in run_checks(extraction, document, TODAY)}


def test_a_consistent_order_has_no_issues() -> None:
    assert codes(build_extraction(), plain_text()) == set()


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
        ({"date": {"value": None}}, "missing_value"),
        ({"description": {"value": None}}, "missing_value"),
        ({"schedule_impact_days": {"figure": "1.5"}}, "days_not_whole"),
        ({"contract_number": {"value": None}}, "label_missed"),
        ({"requested_by": {"value": None}}, "label_missed"),
        ({"schedule_impact_days": {"figure": None}}, "label_missed"),
        ({"contract_number": {"quote": "Bid No. 0042-B"}}, "wrong_number_label"),
        ({"contract_number": {"quote": "CONTRACT CHANGE ORDER NO. 1"}}, "wrong_number_label"),
    ],
)  # fmt: skip
def test_each_rule_fires(changes: dict[str, Any], code: str) -> None:
    assert code in codes(build_extraction(**changes), plain_text())


def test_rules_are_skipped_when_an_input_is_missing() -> None:
    extraction = build_extraction(
        contract_sum_before={"figure": None}, contract_date={"value": None}
    )
    assert codes(extraction, plain_text()) == set()


MONTH_FIRST, DAY_FIRST = "2025-03-04", "2025-04-03"


@pytest.mark.parametrize(
    ("other_text", "expected"),
    [
        ("", MONTH_FIRST),
        ("Site visit 02/25/2025", MONTH_FIRST),
        ("Site visit 25/02/2025", DAY_FIRST),
        ("See section 26.05.19", MONTH_FIRST),
        ("Site visits 25/02/2025 and 02/26/2025", None),
    ],
)
def test_an_ambiguous_date_must_follow_the_order_the_document_uses(
    other_text: str, expected: str | None
) -> None:
    document = plain_text(f"{TEXT}\n{other_text}")
    for value in (MONTH_FIRST, DAY_FIRST):
        extraction = build_extraction(date={"value": value, "quote": "Date: 03/04/2025"})
        found = codes(extraction, document)
        assert found == (set() if value == expected else {"date_order_unclear"})


@pytest.mark.parametrize(
    ("line", "is_missed"),
    [
        ("Contract No: 0042-B", True),
        ("Subcontract No: 0042-B", True),
        ("Contract No:\n04/11/2025", False),
        ("Contract No: 04/11/2025", False),
        ("Contract No:        CO-3", False),
    ],
)
def test_a_blank_contract_number_is_not_a_missed_one(line: str, is_missed: bool) -> None:
    document = plain_text(TEXT.replace("Contract No: 0042-B", line))
    found = codes(build_extraction(contract_number={"value": None}), document)
    assert found == ({"label_missed"} if is_missed else set())


UNCONFIRMED, CONFLICT = {"direction_unconfirmed"}, {"direction_conflict"}


@pytest.mark.parametrize(
    ("line", "figure", "direction", "expected"),
    [
        ("Time is (increased) (decreased) (unchanged) by ( 90 ) days", "90", "increase",
         UNCONFIRMED),
        ("Time will be (X) increased ( ) decreased by 90 days", "90", "increase", set()),
        ("Time will be (X) increased ( ) decreased by 90 days", "90", "decrease", CONFLICT),
        ("Time will be increased [X] decreased [ ] by 90 days", "90", "increase", set()),
        ("Time will be increased [X] decreased [ ] by 90 days", "90", "decrease", CONFLICT),
        ("Time: increased ✔ decreased by 90 days", "90", "increase", UNCONFIRMED),
        ("Time: ( ) increased decreased (X) by 90 days", "90", "increase", UNCONFIRMED),
        ("( ) increased ( ) decreased by 90 days (X) see note", "90", "decrease", UNCONFIRMED),
        ("(X) increased (X) decreased by 90 days", "90", "increase", UNCONFIRMED),
        ("Contract time is: ✔ Unchanged  Increased by  Decreased by", "0", "none", set()),
        ("Contract time is:  Unchanged  Increased by  Decreased by", "0", "none", UNCONFIRMED),
        ("Net increased/decreased time: __0__ Days", "0", "none", set()),
        ("Twenty (20) working days are added", "20", "increase", set()),
        ("Contract time is reduced by 3 days", "3", "decrease", set()),
        ("Time: 3 days", "3", "increase", UNCONFIRMED),
        ("Time: 3 days", "3", "none", UNCONFIRMED),
        ("Time extension: -5 days", "5", "decrease", UNCONFIRMED),
        ("Time change: -5 days", "5", "decrease", set()),
        ("Time change: -5 days", "5", "increase", CONFLICT),
        ("Time change: +10 days", "10", "increase", set()),
        ("The request to extend time by 10 days is denied", "10", "increase", UNCONFIRMED),
        ("Time increased 5 days by Change Order No. 3", "5", "increase", set()),
        ("Change Order No. 3 extends time by 5 days", "5", "increase", set()),
    ],
)  # fmt: skip
def test_days_direction_is_compared_with_the_print(
    line: str, figure: str, direction: str, expected: set[str]
) -> None:
    extraction = build_extraction(
        schedule_impact_days={"quote": line, "figure": figure, "direction": direction}
    )
    assert codes(extraction, plain_text(f"{TEXT}\n{line}")) == expected


@pytest.mark.parametrize(
    ("line", "direction", "expected"),
    [
        ("The sum is increased by Nine Hundred Dollars ($900.00)", "increase", set()),
        ("The sum is increased by Nine Hundred Dollars ($900.00)", "decrease", CONFLICT),
        ("The sum will be increased by this Change Order $ (900.00)", "increase", UNCONFIRMED),
        ("The sum will be increased/decreased by $ (900.00)", "decrease", set()),
        ("Net change to contract - $900.00 increase", "increase", set()),
        ("Net change: -$900.00", "decrease", set()),
        ("Net change: - $900.00", "increase", CONFLICT),
        ("Net change: +$900.00", "increase", set()),
        ("Net change: $900.00", "increase", UNCONFIRMED),
        ("Net change: $900.00", "none", UNCONFIRMED),
        ("Credit for added work: $900.00", "increase", UNCONFIRMED),
        ("Change: Nine Hundred Dollars and 00/100 ($900.00)", "decrease", UNCONFIRMED),
        ("Increase: Nine Hundred and 00/100 ($900.00)", "increase", set()),
        ("Increase: Nine Hundred Dollars and No Cents ($900.00)", "increase", set()),
        ("Increase: Nine Hundred ($900.00)", "increase", set()),
        ("Net change: \u2013$900.00", "decrease", set()),
        ("The sum will not be increased by the claimed $900.00", "increase", UNCONFIRMED),
        ("No increase of $900.00 is allowed", "increase", UNCONFIRMED),
        ("Add an amount not to exceed $900.00", "increase", set()),
        ("Total additions: $900.00", "increase", set()),
        ("Total deductions: $900.00", "decrease", set()),
    ],
)
def test_amount_direction_is_compared_with_the_print(
    line: str, direction: str, expected: set[str]
) -> None:
    extraction = build_extraction(
        amount={"quote": line, "figure": "900.00", "direction": direction},
        contract_sum_before={"figure": None},
    )
    assert codes(extraction, plain_text(f"{TEXT}\n{line}")) == expected


def test_totals_may_differ_by_a_cent() -> None:
    a_cent_off = build_extraction(contract_sum_after={"figure": "48750.01"})
    assert codes(a_cent_off, plain_text()) == set()
    two_cents_off = build_extraction(contract_sum_after={"figure": "48750.02"})
    assert codes(two_cents_off, plain_text()) == {"totals_mismatch"}


def test_matching_totals_confirm_an_unsigned_amount() -> None:
    extraction = build_extraction(amount={"quote": "Deduct from the contract"})
    assert codes(extraction, plain_text()) == set()


OWNER_SIGNED = signature_block("owner_side", "signed")
CONTRACTOR_BLANK = signature_block("contractor", "blank")
SIGNED = [OWNER_SIGNED, signature_block("contractor", "signed")]
FINAL = {"quote": "Status: Approved", "page": 1, "kind": "final"}


@pytest.mark.parametrize(
    ("status", "blocks", "statement", "expected"),
    [
        ("approved", SIGNED, None, set()),
        ("approved", [*SIGNED, signature_block("other", "blank", required="no")], None, set()),
        ("approved", [OWNER_SIGNED, CONTRACTOR_BLANK], None, {"approval_unsupported"}),
        ("approved", [], None, {"approval_unsupported"}),
        ("approved", [], FINAL, set()),
        ("approved", [], {**FINAL, "kind": "other_order"}, {"approval_unsupported"}),
        ("pending", SIGNED, None, {"approval_contradicted"}),
        ("rejected", [], FINAL, {"approval_contradicted"}),
        ("pending", [{**OWNER_SIGNED, "signer_fits_block": "no"}, CONTRACTOR_BLANK], None,
         {"signer_mismatch"}),
        ("pending", [signature_block("owner_side", "unclear")], None, {"signature_unclear"}),
    ],
)  # fmt: skip
def test_approval(status: str, blocks: list[Any], statement: Any, expected: set[str]) -> None:
    extraction = build_extraction(
        approval_status={"value": status}, signature_blocks=blocks, approval_statement=statement
    )
    text = f"{TEXT}\nStatus: Approved"
    assert codes(extraction, pdf(text, text)) == expected


def test_a_doubtful_signature_is_reported_once_and_not_as_an_approval() -> None:
    doubtful = [{**block, "signer_fits_block": "no"} for block in SIGNED]
    extraction = build_extraction(signature_blocks=doubtful)
    assert codes(extraction, pdf()) == {"signer_mismatch"}


@pytest.mark.parametrize("change", [{"page": 2}, {"seen_as": "handwritten"}])
def test_a_typed_approval_must_be_the_reason_for_the_status(change: dict[str, Any]) -> None:
    text = f"{TEXT}\nStatus: Approved"
    extraction = build_extraction(
        approval_status={"value": "approved", **change},
        signature_blocks=[],
        approval_statement=FINAL,
    )
    assert codes(extraction, pdf(text, text)) == {"approval_unsupported"}


@pytest.mark.parametrize(
    ("printed", "quote"),
    [
        ("", "Approved by the City Council"),
        ("Status: Not approved", "Status: Not approved"),
        ("Not valid until approved by the Owner", "Not valid until approved by the Owner"),
        ("Status: Open", "Status: Open"),
    ],
)
def test_a_typed_approval_must_be_printed_and_say_so(printed: str, quote: str) -> None:
    extraction = build_extraction(
        approval_status={"value": "approved"},
        signature_blocks=[],
        approval_statement={"quote": quote, "page": 1, "kind": "final"},
    )
    text = f"{TEXT}\n{printed}"
    assert codes(extraction, pdf(text, text)) == {"approval_unsupported"}


def test_a_pdf_read_without_images_cannot_settle_approval() -> None:
    assert codes(build_extraction(), pdf(image=None)) == {"signatures_not_seen"}


def test_a_photo_page_is_not_unread_but_a_blank_page_without_image_is() -> None:
    text_page = Page(1, TEXT, b"jpeg", TEXT)
    photo, unread = Page(2, "photo", b"jpeg"), Page(2, "", None)
    source = pdf().pdf_path
    assert codes(build_extraction(), Document((text_page, photo), source)) == set()
    assert codes(build_extraction(), Document((text_page, unread), source)) == {"page_unread"}


@pytest.mark.parametrize("quote", ["Net change: ($900.00)", "Net change: -$900.00"])
def test_a_sign_must_be_printed_and_not_only_quoted(quote: str) -> None:
    extraction = build_extraction(
        amount={"quote": quote, "figure": "900.00"}, contract_sum_before={"figure": None}
    )
    assert codes(extraction, plain_text(f"{TEXT}\nNet change: $900.00")) == UNCONFIRMED
    assert codes(extraction, plain_text(f"{TEXT}\n{quote}")) == set()


@pytest.mark.parametrize(
    "total", [{"quote": "made up"}, {"quote": "Contract sum before this change:"}]
)
def test_only_printed_totals_confirm_a_direction(total: dict[str, str]) -> None:
    extraction = build_extraction(amount={"quote": "from the contract"}, contract_sum_before=total)
    assert codes(extraction, plain_text()) == UNCONFIRMED


def test_a_total_cut_short_of_its_scale_confirms_nothing() -> None:
    extraction = build_extraction(amount={"quote": "from the contract"})
    document = plain_text(TEXT.replace("$48,750.00", "$48,750.00 million"))
    assert codes(extraction, document) == UNCONFIRMED


@pytest.mark.parametrize(
    ("quote", "value", "is_labelled"),
    [
        ("Contract No: 0042-B", "0042-B", True),
        ("Subcontract Agreement No. 118-04", "118-04", True),
        ("Agreement # 118-04", "118-04", True),
        ("Bid No. 7 for Contract 118-04", "118-04", True),
        ("Contract/PO No.: 118-04", "118-04", True),
        ("Contract Ref: 118-04", "118-04", True),
        ("Contract Code: 118-04", "118-04", True),
        ("Contract No. (Owner): 118-04", "118-04", True),
        ("Job No. 1042", "1042", False),
        ("Work Order No. 1042", "1042", False),
        ("Contract for Bid No. 77", "77", False),
        ("Contract Modification No. 3", "3", False),
    ],
)
def test_a_contract_number_needs_its_own_label(quote: str, value: str, is_labelled: bool) -> None:
    extraction = build_extraction(contract_number={"quote": quote, "value": value})
    found = codes(extraction, plain_text(f"{TEXT}\n{quote}"))
    assert found == (set() if is_labelled else {"wrong_number_label"})


@pytest.mark.parametrize(
    ("field", "line", "is_missed"),
    [
        ("requested_by", "Requested by: Alder Civil LLC", True),
        ("requested_by", "Requested by: ____________", False),
        ("requested_by", "Requested by:        Date: 3/18/25", False),
        ("requested_by", "Requested by: N/A", False),
        ("requested_by", "Work requested by the inspector", False),
        ("schedule_impact_days", "Twenty (20) working days are added to the contract time", True),
        ("schedule_impact_days", "Contract time is increased by ____ days", False),
        ("schedule_impact_days", "Payment is due within 30 days", False),
        ("schedule_impact_days", "Contract time: 200 days", False),
    ],
)
def test_a_null_is_flagged_only_when_its_label_has_a_value(
    field: str, line: str, is_missed: bool
) -> None:
    text = TEXT.replace("Requested by: Alder Civil LLC", "")
    text = text.replace("Contract time is increased by 5 days.", "")
    extraction = build_extraction(
        requested_by={"value": None, "quote": ""},
        schedule_impact_days={"figure": None, "direction": "unclear", "quote": ""},
    )
    found = run_checks(extraction, plain_text(f"{text}\n{line}"), TODAY)
    assert [(issue.code, issue.field) for issue in found] == (
        [("label_missed", field)] if is_missed else []
    )


@pytest.mark.parametrize(
    ("line", "is_supported"),
    [
        ("[X] Approved [ ] Rejected", True),
        ("[ ] Approved [X] Rejected", False),
        ("[ ] Approved [ ] Rejected", False),
        ("Approved / Rejected", False),
        ("Approved by: ______", False),
        ("Approved by:        Date:", False),
        ("Approved by: Dana Whitlock", True),
        ("Approved by the Council on May 5, 2025", True),
        ("This order must be approved by the City Council", False),
        ("Approved as to form", False),
        ("Approved subject to funding", False),
        ("Approved upon execution by the Owner", False),
        ("Approved based upon the attached proposal", True),
        ("Approved by Owner: Jane Hall, 5/2/2025", True),
        ("Approved by Owner: ____", False),
        ("Approved by: Date: 5/2/2025", False),
        ("__X__ Approved   ____ Rejected", True),
        ("____ Approved   __X__ Rejected", False),
    ],
)
def test_approval_wording_must_be_unconditional(line: str, is_supported: bool) -> None:
    seen_as = "mark" if has_box(line) else "typed"
    extraction = build_extraction(
        approval_status={"value": "approved", "quote": line, "seen_as": seen_as},
        signature_blocks=[],
        approval_statement={"quote": line, "page": 1, "kind": "final"},
    )
    found = codes(extraction, plain_text(f"{TEXT}\n{line}"))
    assert found == (set() if is_supported else {"approval_unsupported"})


@pytest.mark.parametrize(
    "neighbours",
    [("This order is not valid until signed.", "Schedule is not affected"),
     ("Warranty: [X] Yes [ ] No", "Alternate 2 was declined.")],
)  # fmt: skip
def test_the_lines_around_an_approval_do_not_change_it(neighbours: tuple[str, str]) -> None:
    before, after = neighbours
    text = f"{TEXT}\n{before}\nStatus: Approved\n{after}"
    extraction = build_extraction(
        approval_status={"value": "approved", "quote": "Status: Approved"},
        signature_blocks=[],
        approval_statement=FINAL,
    )
    assert codes(extraction, plain_text(text)) == set()


@pytest.mark.parametrize(
    ("line", "is_printed"),
    [
        ("Owner: ____________", False),
        ("Owner: ____________\nDana Whitlock", False),
        ("Attended by the Owner and Dana Whitlock", False),
        ("Owner: Dana Whitlock", True),
        ("Owner: /s/ Dana Whitlock", True),
        ("Electronically signed by Dana Whitlock", True),
    ],
)
def test_a_signature_in_pasted_text_must_be_printed(line: str, is_printed: bool) -> None:
    owner = {**OWNER_SIGNED, "label": "Owner:", "signer": "Dana Whitlock"}
    extraction = build_extraction(approval_status={"value": "approved"}, signature_blocks=[owner])
    found = codes(extraction, plain_text(f"{TEXT}\n{line}"))
    assert found == (set() if is_printed else {"signature_not_printed"})


@pytest.mark.parametrize("change", [{"state": "unclear"}, {"signer_fits_block": "no"}])
def test_a_signature_issue_names_the_page_of_its_block(change: dict[str, str]) -> None:
    blocks = [{**OWNER_SIGNED, "page": 5, **change}]
    issues = run_checks(build_extraction(signature_blocks=blocks), pdf(), TODAY)
    assert [issue.page for issue in issues] == [5]
