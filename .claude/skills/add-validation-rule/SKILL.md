---
name: add-validation-rule
description: Use when adding or changing a validation check, when a wrong value passed without review, or when a correct value is flagged by mistake.
---

# Add a validation rule

## 1. Reproduce it

Write the test first, in `tests/test_checks.py` for a rule or in the test file of the module at fault. Change one thing in the clean order. For example, this is how to test the existing date rule:

```python
def test_an_order_dated_far_ahead_is_flagged() -> None:
    extraction = build_extraction(date={"value": "2031-03-18"})
    assert codes(extraction, plain_text()) == {"date_out_of_range"}
```

Run yours and see it fail for the reason you expect. If it passes, a rule already covers the case: keep the test if it adds something, and stop.

## 2. Put the fix in the right place

| Problem | Place |
|---|---|
| The page prints the value, but the code does not recognise it | `values.py`, `dates.py`, `direction.py` or `approval.py` |
| Fields contradict each other, or a value is implausible | a `_check_...` function in `checks.py`, listed in `run_checks` |
| The answer is right but needs interpretation | `_field_limits` in `confidence.py` |

Choose the cap: `WRONG` if the value itself is implausible, `UNSURE` if the value may be right and something else wrong.

Write the message for a reviewer who has not read the code. Say what looks wrong and what to compare.

## 3. Test for false alarms

Add cases to the same test that must **not** be flagged:

- the ordinary wording of the same thing
- a credit, a no-cost change and a time-only change, if the rule touches amounts or days
- a blank label, and unrelated text on the line above and below

## 4. Finish

1. `make check` passes.
2. Remove the new rule and confirm that its test fails. Then put it back.
3. If the rule changes what goes to review, update `WRITEUP.md`. Its results were measured before your change, so say so.
