"""Renders the result: JSON for programs, and a review note for people."""

import json
from typing import Any

from .checks import Issue
from .confidence import Assessment, Score
from .document import Document
from .models import FIELDS, ChangeOrder, FieldReading, RawExtraction

SCHEMA_URL = "https://json-schema.org/draft/2020-12/schema"
QUOTE_INDENT = " " * 33


def build_output(extraction: RawExtraction, assessment: Assessment) -> ChangeOrder:
    fields: dict[str, Any] = {
        field: {
            "value": getattr(extraction, field).value,
            "confidence": assessment.scores[field].confidence,
        }
        for field in FIELDS
    }
    days = extraction.schedule_impact_days.value
    if days is not None and days % 1:
        fields["schedule_impact_days"]["value"] = None  # the schema has whole days only
    return ChangeOrder.model_validate({**fields, "needs_review": assessment.needs_review})


def to_json(change_order: ChangeOrder) -> str:
    """One line per field, so that a result fits on a screen and gives a readable diff.

    Non-ASCII characters stay escaped: they could control a terminal or not fit its encoding.
    """
    lines = [
        f"  {json.dumps(key)}: {json.dumps(value)}"
        for key, value in change_order.model_dump(mode="json").items()
    ]
    return "{\n" + ",\n".join(lines) + "\n}"


def schema_json() -> str:
    schema = {"$schema": SCHEMA_URL, **ChangeOrder.model_json_schema(mode="serialization")}
    return json.dumps(schema, indent=2)


def review_note(
    document_name: str, extraction: RawExtraction, document: Document, assessment: Assessment
) -> str:
    issues = assessment.issues
    lines = [
        f"{_one_line(document_name)}  ({_count(len(document.pages), 'page')})",
        f"NEEDS REVIEW: {_count(len(issues), 'reason')}" if issues else "No review needed",
    ]
    for number, issue in enumerate(issues, start=1):
        lines += _issue_lines(number, issue)
    lines.append("EVIDENCE")
    for field in FIELDS:
        lines += _evidence_lines(field, getattr(extraction, field), assessment.scores[field])
    return "\n".join(lines)


def _issue_lines(number: int, issue: Issue) -> list[str]:
    page = f", page {issue.page}" if issue.page else ""
    return [
        f"  {number}. {_one_line(issue.message)}  [{issue.code}]",
        f"     {issue.field or 'document'}{page}",
    ]


def _evidence_lines(field: str, reading: FieldReading, score: Score) -> list[str]:
    value = "null" if reading.value is None else str(reading.value)
    page = f"p{reading.page}" if reading.page else "-"
    lines = [f"  {field:<21}{score.confidence:.2f}  {page:<4}{_one_line(value)}"]
    if reading.quote:
        lines.append(f'{QUOTE_INDENT}"{_one_line(reading.quote)}"')
    if reading.issue_note:
        lines.append(f"{QUOTE_INDENT}note: {_one_line(reading.issue_note)}")
    return lines


def _one_line(text: str) -> str:
    """Document text must not add lines to the note or send control codes to the terminal."""
    return "".join(c if c.isprintable() else "\ufffd" for c in " ".join(text.split()))


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"
