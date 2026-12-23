"""Renders the result: JSON for programs, and a review note for people."""

import json
from pathlib import Path
from typing import Any

from .confidence import Assessment
from .document import Document
from .models import FIELDS, ChangeOrder, RawExtraction

SCHEMA_URL = "https://json-schema.org/draft/2020-12/schema"


def build_output(raw: RawExtraction, assessment: Assessment) -> ChangeOrder:
    fields: dict[str, Any] = {
        name: {"value": getattr(raw, name).value, "confidence": assessment.scores[name].confidence}
        for name in FIELDS
    }
    return ChangeOrder.model_validate({**fields, "needs_review": assessment.needs_review})


def to_json(result: ChangeOrder) -> str:
    """One line per field, so that a result fits on a screen and gives a readable diff."""
    items = result.model_dump(mode="json").items()
    lines = (f"  {json.dumps(name)}: {json.dumps(v, ensure_ascii=False)}" for name, v in items)
    return "{\n" + ",\n".join(lines) + "\n}"


def schema_json() -> str:
    schema = {"$schema": SCHEMA_URL, **ChangeOrder.model_json_schema(mode="serialization")}
    return json.dumps(schema, indent=2)


def review_note(name: str, raw: RawExtraction, document: Document, assessment: Assessment) -> str:
    count = len(assessment.issues)
    verdict = f"NEEDS REVIEW: {count} reason{'s' * (count != 1)}" if count else "No review needed"
    lines = [f"{name}  ({len(document.pages)} page{'s' * (len(document.pages) != 1)})", verdict]
    for number, issue in enumerate(assessment.issues, start=1):
        where = ", ".join(
            [issue.field or "document", *([f"page {issue.page}"] if issue.page else [])]
        )
        lines += [f"  {number}. {issue.message}  [{issue.code}]", f"     {where}"]

    lines.append("EVIDENCE")
    for field in FIELDS:
        reading, score = getattr(raw, field), assessment.scores[field]
        value = "null" if reading.value is None else str(reading.value)
        page = f"p{reading.page}" if reading.page else "-"
        lines.append(f"  {field:<21}{score.confidence:.2f}  {page:<4}{value}")
        if reading.quote:
            lines.append(f'{"":33}"{" ".join(reading.quote.split())}"')
        if reading.issue_note:
            lines.append(f"{'':33}note: {reading.issue_note}")
    return "\n".join(lines)


def display_name(path: Path) -> str:
    return "pasted text" if str(path) == "-" else path.name
