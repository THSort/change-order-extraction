import json
from typing import Any

import pytest
import run_eval
from run_eval import BASE_LABEL, BASE_ORDER, DAMAGED_ORDERS, LABELS, SCORED_FIELDS

EXPECTED: dict[str, Any] = json.loads(LABELS.read_text())[BASE_LABEL]


def correct_output_except(needs_review: bool = False, **values: Any) -> run_eval.Output:
    answers = {**EXPECTED, **values}
    fields = {field: {"value": answers[field], "confidence": 0.95} for field in SCORED_FIELDS}
    issues = ["some_issue"] if needs_review else []
    return {**fields, "needs_review": needs_review, "issues": issues}


@pytest.mark.parametrize(
    ("field", "value", "expected", "is_right"),
    [
        ("amount", None, None, True),
        ("amount", 0, None, False),
        ("amount", None, 0, False),
        ("change_order_number", "02", "2", False),
        ("requested_by", "Dana Ruiz, Alder Civil", "Dana Ruiz", True),
        ("requested_by", "Dana", "Dana Ruiz", False),
    ],
)
def test_an_answer_is_right_or_wrong(field: str, value: Any, expected: Any, is_right: bool) -> None:
    assert run_eval.is_right(field, value, expected) is is_right


def test_only_a_wrong_critical_value_without_review_is_an_unflagged_error() -> None:
    outputs = [
        correct_output_except(amount=1),
        correct_output_except(amount=1, needs_review=True),
        correct_output_except(date="2025-01-01"),
        correct_output_except(),
    ]
    scores = run_eval.score_values([(BASE_LABEL, o) for o in outputs], {BASE_LABEL: EXPECTED})
    assert len(scores["errors"]) == 3 and len(scores["unflagged_critical_errors"]) == 1
    assert scores["by_field"]["amount"] == {"right": 2, "wrong": 2}


@pytest.mark.parametrize(
    ("result", "expects_review", "verdict"),
    [
        (correct_output_except(), False, "ok"),
        (correct_output_except(amount=1), False, "FAIL"),
        (correct_output_except(amount=1, needs_review=True), False, "ok"),
        (correct_output_except(), True, "FAIL"),
        (None, False, "NO RESULT"),
    ],
)
def test_a_damaged_order_must_be_right_or_reviewed(
    result: run_eval.Output | None, expects_review: bool, verdict: str
) -> None:
    expected = {**EXPECTED, "needs_review": expects_review}
    assert run_eval.describe_damage_outcome(result, expected).startswith(verdict)


def test_every_damaged_order_was_really_changed() -> None:
    texts = [order.text for order in DAMAGED_ORDERS.values()]
    assert len({BASE_ORDER, *texts}) == len(texts) + 1
