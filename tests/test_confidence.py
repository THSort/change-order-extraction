from typing import Any

import pytest
from conftest import TEXT, TODAY, build_extraction, pdf, plain_text, signature_block

from change_order.checks import run_checks
from change_order.confidence import Assessment, assess
from change_order.document import Document, Page
from change_order.models import FIELDS, RawExtraction


def judge(extraction: RawExtraction, document: Document) -> Assessment:
    return assess(extraction, document, run_checks(extraction, document, TODAY))


def test_a_clean_order_passes() -> None:
    result = judge(build_extraction(), plain_text())
    assert not result.needs_review
    assert result.scores["amount"].confidence == 0.95
    assert result.scores["description"].confidence == 0.75


@pytest.mark.parametrize(
    ("changes", "field", "score"),
    [
        ({"contract_number": {"quote": "Contract No: 9999"}}, "contract_number", 0.30),
        ({"contract_number": {"value": "0042-C"}}, "contract_number", 0.30),
        ({"project_name": {"value": "Elm Street Bridge"}}, "project_name", 0.30),
        ({"requested_by": {"value": "Elm Paving Inc"}}, "requested_by", 0.30),
        ({"date": {"value": "2025-03-19"}}, "date", 0.30),
        ({"project_name": {"value": "Mill Creek Bridge Repair"}}, "project_name", 0.30),
        ({"project_name": {"value": "Mill Creek"}}, "project_name", 0.60),
        ({"requested_by": {"value": "Contractor LLC"}}, "requested_by", 0.30),
        (
            {"requested_by": {"value": "Contractor LLC", "issue": "role_resolved"}},
            "requested_by",
            0.75,
        ),
        ({"amount": {"figure": "1251.00"}}, "amount", 0.30),
        ({"schedule_impact_days": {"figure": "6"}}, "schedule_impact_days", 0.30),
        ({"approval_status": {"quote": "Awaiting the Mayor"}}, "approval_status", 0.30),
        ({"approval_status": {"value": "rejected"}}, "approval_status", 0.30),
        ({"date": {"issue": "conflicting"}}, "date", 0.30),
        ({"requested_by": {"quote": "Alder Civil LLC"}}, "requested_by", 0.75),
        ({"requested_by": {"value": None, "quote": ""}}, "requested_by", 0.60),
        ({"approval_status": {"value": None}}, "approval_status", 0.60),
        ({"contract_number": {"value": None, "issue": "illegible"}}, "contract_number", 0.30),
        ({"contract_sum_after": {"figure": "1.00"}}, "amount", 0.60),
    ],
)
def test_scores(changes: dict[str, Any], field: str, score: float) -> None:
    result = judge(build_extraction(**changes), plain_text())
    assert result.scores[field].confidence == score
    assert result.needs_review is (score < 0.70)


def test_review_and_reasons_always_agree() -> None:
    result = judge(build_extraction(), pdf("garbage" * 30, "garbage"))
    low = {name for name in FIELDS if result.scores[name].confidence < 0.70}
    assert low and low <= {issue.field for issue in result.issues}
    assert all(issue.message for issue in result.issues)


def test_absence_is_not_trusted_when_a_page_was_unread() -> None:
    extraction = build_extraction(requested_by={"value": None, "quote": ""})
    document = Document((Page(1, TEXT, b"jpeg", TEXT), Page(2, "")), pdf().pdf_path)
    assert judge(extraction, document).scores["requested_by"].confidence == 0.30
    cut_short = Document((Page(1, TEXT),), truncated=True)
    assert judge(extraction, cut_short).scores["requested_by"].confidence == 0.30


def test_handwritten_and_typed_approval_score_differently() -> None:
    signed = [signature_block("owner_side", "signed"), signature_block("contractor", "signed")]
    ink = build_extraction(approval_status={"value": "approved"}, signature_blocks=signed)
    assert judge(ink, pdf()).scores["approval_status"].confidence == 0.75

    text = TEXT + "\nStatus: Approved"
    typed = build_extraction(
        approval_status={"value": "approved", "quote": "Status: Approved"},
        approval_statement={"quote": "Status: Approved", "page": 1, "kind": "final"},
        signature_blocks=[],
    )
    assert judge(typed, pdf(text, text)).scores["approval_status"].confidence == 0.95


@pytest.mark.parametrize("field", FIELDS)
def test_a_reported_problem_always_lowers_the_score(field: str) -> None:
    before = judge(build_extraction(), plain_text()).scores[field].confidence
    for issue in ("illegible", "conflicting", "inferred_only"):
        extraction = build_extraction(**{field: {"issue": issue}})
        assert judge(extraction, plain_text()).scores[field].confidence < before


def test_a_numeric_date_that_could_be_read_two_ways_scores_lower() -> None:
    document = plain_text(TEXT.replace("March 18, 2025", "03/04/2025"))
    extraction = build_extraction(date={"value": "2025-03-04", "quote": "Date: 03/04/2025"})
    assert judge(extraction, document).scores["date"].confidence == 0.75


@pytest.mark.parametrize(("issue", "score"), [("none", 0.90), ("inferred_only", 0.75)])
def test_a_field_that_is_not_in_the_document_may_be_null(issue: str, score: float) -> None:
    extraction = build_extraction(requested_by={"value": None, "quote": "", "issue": issue})
    result = judge(extraction, plain_text(TEXT.replace("Requested by: Alder Civil LLC", "")))
    assert result.scores["requested_by"].confidence == score and not result.needs_review


@pytest.mark.parametrize(
    ("line", "score"),
    [
        ("[ ] Approved [X] Rejected", 0.75),
        ("Rejected: not approved by the Owner", 0.75),
        ("[ ] Approved [ ] Rejected", 0.30),
        ("[X] Approved [ ] Rejected", 0.30),
        ("Not rejected", 0.30),
    ],
)
def test_a_rejection_must_be_printed_and_chosen(line: str, score: float) -> None:
    extraction = build_extraction(approval_status={"value": "rejected", "quote": line})
    result = judge(extraction, plain_text(f"{TEXT}\n{line}"))
    assert result.scores["approval_status"].confidence == score


def test_a_requester_may_be_named_only_in_the_ocr_reading() -> None:
    extraction = build_extraction(requested_by={"quote": "Alder Civil LLC", "value": "Dana Ruiz"})
    scan = pdf("", f"{TEXT}\nSigned, Dana Ruiz")
    assert judge(extraction, scan).scores["requested_by"].confidence == 0.75


@pytest.mark.parametrize(
    ("field", "line", "quote", "value", "is_whole"),
    [
        ("amount", "Add $45K to the contract", "Add $45", "45", False),
        ("amount", "Add $45 thousand", "Add $45", "45", False),
        ("amount", "Add $1.2\nmillion", "Add $1.2", "1.2", False),
        ("amount", "Add 10 days", "Add 10", "10", False),
        ("amount", "Add $45 to the contract", "Add $45", "45", True),
        ("amount", "Add $45.00   Days added: 10", "Add $45.00", "45", True),
        ("amount", "Add 45.00   Days added: 10", "Add 45.00", "45", True),
        ("schedule_impact_days", "Days added: 2 weeks", "Days added: 2", "2", False),
        ("schedule_impact_days", "Days added: 2   Date: May 1", "Days added: 2", "2", True),
        ("schedule_impact_days", "Add 12 working days", "Add 12", "12", True),
        ("schedule_impact_days", "No change in price", "No change", "0", False),
        ("schedule_impact_days", "Time: No change\nPrice: $5", "No change", "0", True),
    ],
)
def test_a_figure_is_checked_with_the_unit_printed_after_its_quote(
    field: str, line: str, quote: str, value: str, is_whole: bool
) -> None:
    direction = "none" if value == "0" else "increase"
    changes = {"quote": quote, "figure": value, "direction": direction}
    extraction = build_extraction(**{field: changes, "contract_sum_before": {"figure": None}})
    result = judge(extraction, plain_text(f"{TEXT}\n{line}"))
    assert result.scores[field].confidence == (0.95 if is_whole else 0.30)


@pytest.mark.parametrize(("printed", "score"), [("7A", 0.30), ("7-B", 0.30), ("7", 0.95)])
def test_an_identifier_must_not_be_cut_short_by_its_quote(printed: str, score: float) -> None:
    extraction = build_extraction(change_order_number={"value": "7", "quote": "Order Number: 7"})
    document = plain_text(TEXT.replace("Number: 4", f"Number: {printed}"))
    assert judge(extraction, document).scores["change_order_number"].confidence == score
