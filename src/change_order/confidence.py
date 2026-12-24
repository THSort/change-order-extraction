"""Scores each answer from its evidence, and decides whether a person should look.

The score ranks what to check first. It is not a probability. Only six values are used,
because finer ones would claim a precision that we have not measured.
"""

from dataclasses import dataclass
from typing import Any

from .approval import has_typed_approval, is_rejection_printed
from .checks import NAMED_REQUESTER, REQUESTER_LABELS, UNSURE, WRONG, Issue
from .dates import has_ambiguous_date, supports_date
from .document import Document
from .evidence import (
    Match,
    contains,
    has_most_words,
    match_quote,
    printed_lines,
    printed_statements,
)
from .models import FIELDS, Citation, FieldReading, RawExtraction
from .values import cuts_name_short, supports_amount, supports_days, supports_identifier

CONFIRMED = 0.95
ABSENT = 0.90
CONFIRMED_ONCE = 0.85
SUPPORTED = 0.75
REVIEW_BELOW = 0.70

# Most approved orders are signed by hand, and only the model can see ink. This was below
# REVIEW_BELOW until repeated signature runs gave no unflagged false approval (see WRITEUP.md).
# For a model that has not passed them, set it back to UNSURE.
SIGNED_BY_HAND = 0.75


@dataclass(frozen=True)
class Score:
    confidence: float
    review_reason: str = ""


MATCH_SCORES = {
    Match.CONFIRMED_TWICE: Score(CONFIRMED),
    Match.PLAIN_TEXT: Score(CONFIRMED),
    Match.CONFIRMED_ONCE: Score(CONFIRMED_ONCE),
    Match.PARTIAL: Score(SUPPORTED),
}


@dataclass(frozen=True)
class Assessment:
    scores: dict[str, Score]
    issues: list[Issue]

    @property
    def needs_review(self) -> bool:
        return bool(self.issues)


def assess(extraction: RawExtraction, document: Document, issues: list[Issue]) -> Assessment:
    """A field scores the lowest limit that applies. Every low score becomes an issue."""
    scores: dict[str, Score] = {}
    low_score_issues: list[Issue] = []
    for field in FIELDS:
        field_issues = [issue for issue in issues if issue.field == field]
        limits = [Score(issue.max_confidence, issue.message) for issue in field_issues]
        score = _lowest(_score_evidence(field, extraction, document), *limits)
        scores[field] = score
        if score.confidence < REVIEW_BELOW and not field_issues:
            page = getattr(extraction, field).page
            low_score_issues.append(Issue("low_confidence", score.review_reason, field, page=page))
    return Assessment(scores, issues + low_score_issues)


def _lowest(*scores: Score) -> Score:
    return min(scores, key=lambda score: score.confidence)


def _score_evidence(field: str, extraction: RawExtraction, document: Document) -> Score:
    reading: FieldReading = getattr(extraction, field)
    if reading.issue in ("illegible", "conflicting"):
        return Score(WRONG, reading.issue_note or f"The document is {reading.issue} here.")
    if reading.value is None:
        return _score_absence(reading, document)
    if reading.issue == "inferred_only":
        return Score(WRONG, reading.issue_note or "The value is only suggested, not stated.")
    if field == "approval_status":
        return _score_approval(extraction, document)
    return _lowest(_score_value(field, reading, document), *_field_limits(field, reading))


def _score_absence(reading: FieldReading, document: Document) -> Score:
    if document.truncated or document.unread_pages:
        return Score(WRONG, "Not found, but part of the document was not read.")
    if reading.issue == "inferred_only":
        return Score(SUPPORTED)
    return Score(ABSENT)


def _score_approval(extraction: RawExtraction, document: Document) -> Score:
    reading, statement = extraction.approval_status, extraction.approval_statement
    if reading.value == "approved":
        if statement and has_typed_approval(extraction, document):
            return _score_quote(statement, document)
        return Score(SIGNED_BY_HAND)
    if reading.value == "rejected" and not is_rejection_printed(extraction, document):
        return Score(WRONG, "The text does not clearly state a rejection.")
    supported = Score(SUPPORTED)
    if reading.quote and reading.seen_as == "typed":
        return _lowest(supported, _score_quote(reading, document))
    return supported


def _score_value(field: str, reading: FieldReading, document: Document) -> Score:
    match = match_quote(reading, document)
    if match is not Match.NOT_FOUND and not _supports_value(field, reading, document):
        return Score(WRONG, "The quoted words, as printed, do not state this value.")
    return _score_match(match, document)


def _score_quote(citation: Citation, document: Document) -> Score:
    return _score_match(match_quote(citation, document), document)


def _score_match(match: Match, document: Document) -> Score:
    if match is not Match.NOT_FOUND:
        return MATCH_SCORES[match]
    if document.has_images:
        return Score(UNSURE, "The quoted words were seen only in the page image.")
    return Score(WRONG, "The quoted words are not in the document.")


def _supports_value(field: str, reading: FieldReading, document: Document) -> bool:
    quote = reading.quote
    value: Any = reading.value
    match field:
        case "amount":
            statements = printed_statements(reading, document)
            return all(supports_amount(statement, abs(value)) for statement in statements)
        case "schedule_impact_days":
            statements = printed_statements(reading, document)
            return all(supports_days(statement, abs(value)) for statement in statements)
        case "date":
            return supports_date(quote, value)
        case "contract_number" | "change_order_number":
            return _states_identifier(reading, value, document)
        case "project_name":
            return contains(quote, value)
        case "requested_by" if NAMED_REQUESTER.search(quote) and reading.issue != "role_resolved":
            return contains(quote, value)
        case "requested_by":  # the name may be on another line, such as an email signature
            whole_text = "\n".join(text for page in document.pages for text in page.readings)
            return has_most_words(whole_text, value)
        case _:
            return True


def _states_identifier(reading: FieldReading, identifier: str, document: Document) -> bool:
    """The quote "CO 7" may be cut from "CO 7A", so a printed line must state it as well."""
    lines = printed_lines(reading, document) or [reading.quote]
    return supports_identifier(reading.quote, identifier) and any(
        supports_identifier(line, identifier) for line in lines
    )


def _field_limits(field: str, reading: FieldReading) -> list[Score]:
    """Caps for answers that need interpretation, however well their quote matches."""
    if field == "description":
        return [Score(SUPPORTED)]
    if field == "project_name" and cuts_name_short(reading.quote, str(reading.value)):
        return [Score(UNSURE, "The quoted name goes on after this value.")]
    if field == "requested_by" and not _is_labelled_requester(reading):
        return [Score(SUPPORTED)]
    if field == "date" and has_ambiguous_date(reading.quote):
        return [Score(SUPPORTED)]
    return []


def _is_labelled_requester(reading: FieldReading) -> bool:
    has_label = any(contains(reading.quote, label) for label in REQUESTER_LABELS)
    return has_label and contains(reading.quote, str(reading.value))
