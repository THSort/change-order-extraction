from conftest import TODAY, build_extraction, plain_text

from change_order.checks import run_checks
from change_order.confidence import assess
from change_order.report import review_note


def test_the_note_gives_each_reason_and_the_evidence() -> None:
    extraction = build_extraction(
        contract_sum_after={"figure": "48000.00"}, amount={"issue_note": "The scan is faint."}
    )
    document = plain_text()
    issues = run_checks(extraction, document, TODAY)
    note = review_note("order.txt", extraction, document, assess(extraction, document, issues))
    lines = [" ".join(line.split()) for line in note.splitlines()]
    assert lines[:2] == ["order.txt (1 page)", "NEEDS REVIEW: 1 reason"]
    assert "but 48,000.00 is printed" in lines[2] and lines[2].endswith("[totals_mismatch]")
    assert lines[3] == "amount, page 1"
    amount = lines.index("amount 0.60 p1 -1250.00")
    assert lines[amount + 1] == '"Deduct from the contract: ($1,250.00)"'
    assert lines[amount + 2] == "note: The scan is faint."
