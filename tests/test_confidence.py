import datetime
from typing import Any

import pytest
from conftest import TEXT, Build, block, pdf

from change_order.checks import run_checks
from change_order.confidence import SIGNED_BY_HAND, Assessment, assess
from change_order.document import Document, Page
from change_order.models import FIELDS, RawExtraction


def judge(raw: RawExtraction, document: Document) -> Assessment:
    return assess(raw, document, run_checks(raw, document, datetime.date(2025, 6, 1)))


def test_a_clean_order_passes(build: Build, pasted: Document) -> None:
    result = judge(build(), pasted)
    assert not result.needs_review
    assert result.scores["amount"].confidence == 0.95
    assert result.scores["description"].confidence == 0.75


@pytest.mark.parametrize(
    ("changes", "field", "score"),
    [
        ({"contract_number": {"quote": "Contract No: 9999"}}, "contract_number", 0.30),
        ({"contract_number": {"value": "0042-C"}}, "contract_number", 0.30),
        ({"date": {"issue": "conflicting"}}, "date", 0.30),
        ({"requested_by": {"quote": "Alder Civil LLC"}}, "requested_by", 0.75),
        ({"requested_by": {"value": None, "quote": ""}}, "requested_by", 0.90),
        ({"requested_by": {"value": None, "issue": "inferred_only"}}, "requested_by", 0.75),
        ({"approval_status": {"value": None}}, "approval_status", 0.60),
        ({"contract_number": {"value": None, "issue": "illegible"}}, "contract_number", 0.30),
        ({"contract_sum_after": {"figure": "1.00"}}, "amount", 0.60),
    ],
)
def test_scores(
    build: Build, pasted: Document, changes: dict[str, Any], field: str, score: float
) -> None:
    result = judge(build(**changes), pasted)
    assert result.scores[field].confidence == score
    assert result.needs_review is (score < 0.70)


def test_review_and_reasons_always_agree(build: Build) -> None:
    result = judge(build(), pdf("garbage" * 30, "garbage"))
    low = {name for name in FIELDS if result.scores[name].confidence < 0.70}
    assert low and low <= {issue.field for issue in result.issues}
    assert all(issue.message for issue in result.issues)


def test_absence_is_not_trusted_when_a_page_was_unread(build: Build) -> None:
    raw = build(requested_by={"value": None, "quote": ""})
    document = Document((Page(1, TEXT, b"jpeg", TEXT), Page(2, "")), pdf().source)
    assert judge(raw, document).scores["requested_by"].confidence == 0.30


def test_handwritten_and_typed_approval_score_differently(build: Build) -> None:
    signed = [block("owner_side", "signed"), block("contractor", "signed")]
    ink = build(approval_status={"value": "approved"}, signature_blocks=signed)
    assert judge(ink, pdf()).scores["approval_status"].confidence == SIGNED_BY_HAND

    text = TEXT + "\nStatus: Approved"
    typed = build(
        approval_status={"value": "approved", "quote": "Status: Approved"},
        approval_statement={"quote": "Status: Approved", "page": 1, "kind": "final"},
        signature_blocks=[],
    )
    assert judge(typed, pdf(text, text)).scores["approval_status"].confidence == 0.95


@pytest.mark.parametrize("field", FIELDS)
def test_a_reported_problem_never_raises_a_score(
    build: Build, pasted: Document, field: str
) -> None:
    before = judge(build(), pasted).scores[field].confidence
    for issue in ("illegible", "conflicting", "inferred_only"):
        assert judge(build(**{field: {"issue": issue}}), pasted).scores[field].confidence < before
