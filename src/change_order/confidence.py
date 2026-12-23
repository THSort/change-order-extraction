"""Scores each answer from its evidence, and decides whether a person should look.

The score ranks what to check first. It is not a probability. Only six values are used,
because finer ones would claim a precision that we have not measured.
"""

from dataclasses import dataclass

from . import evidence
from .checks import UNSURE, WRONG, Issue, has_ambiguous_date, has_typed_approval
from .document import Document
from .evidence import Match
from .models import FIELDS, RawExtraction

CONFIRMED = 0.95
CONFIRMED_ONCE = 0.85
SUPPORTED = 0.75
ABSENT = 0.90
REVIEW_BELOW = 0.70

# Most approved orders are signed by hand, and only the model can see ink. This was below
# REVIEW_BELOW until repeated signature runs gave no unflagged false approval (see WRITEUP.md).
# For a model that has not passed them, set it back to UNSURE.
SIGNED_BY_HAND = 0.75

MATCH_SCORES = {
    Match.CONFIRMED_TWICE: (CONFIRMED, "quote found by both readings"),
    Match.PASTED: (CONFIRMED, "quote found in the pasted text"),
    Match.CONFIRMED_ONCE: (CONFIRMED_ONCE, "quote found by one of two readings"),
    Match.PARTIAL: (SUPPORTED, "most of the quote found"),
}
REQUESTER_LABEL = ("requested by", "requester", "requesting party", "proposed by", "ordered by")


@dataclass(frozen=True)
class Score:
    confidence: float
    reason: str


@dataclass(frozen=True)
class Assessment:
    scores: dict[str, Score]
    issues: list[Issue]

    @property
    def needs_review(self) -> bool:
        return bool(self.issues)


def assess(raw: RawExtraction, document: Document, issues: list[Issue]) -> Assessment:
    """A field scores the lowest limit that applies. Every low score becomes an issue."""
    scores: dict[str, Score] = {}
    low: list[Issue] = []
    for name in FIELDS:
        own = [issue for issue in issues if issue.field == name]
        limits = [Score(issue.limit, issue.message) for issue in own]
        scores[name] = min([*_evidence_limits(name, raw, document), *limits],
                           key=lambda score: score.confidence)  # fmt: skip
        if scores[name].confidence < REVIEW_BELOW and not own:
            page = getattr(raw, name).page
            low.append(Issue("low_confidence", scores[name].reason, name, page=page))
    return Assessment(scores, issues + low)


def _evidence_limits(name: str, raw: RawExtraction, document: Document) -> list[Score]:
    reading = getattr(raw, name)
    if reading.issue in ("illegible", "conflicting"):
        return [Score(WRONG, reading.issue_note or f"The document is {reading.issue} here.")]
    if reading.value is None:
        return [_absent(reading.issue == "inferred_only", document)]
    if reading.issue == "inferred_only":
        return [Score(WRONG, reading.issue_note or "The value is only suggested, not stated.")]
    if name == "approval_status" and not (reading.value == "approved" and has_typed_approval(raw)):
        if reading.value == "approved":
            return [Score(SIGNED_BY_HAND, "Approval rests on handwritten signatures.")]
        return [Score(SUPPORTED, "read from the approval section")]

    limits = [_quote_score(name, raw, document)]
    if name == "description":
        limits.append(Score(SUPPORTED, "a summary cannot be proved complete"))
    if name == "requested_by" and not _is_labelled_requester(reading.quote, reading.value):
        limits.append(Score(SUPPORTED, "the requester is shown but not labelled"))
    if name == "date" and has_ambiguous_date(reading.quote):
        limits.append(Score(SUPPORTED, "month-first order is assumed"))
    return limits


def _absent(has_candidate: bool, document: Document) -> Score:
    if document.truncated or any(p.is_unread for p in document.pages if not document.is_pasted):
        return Score(WRONG, "Not found, but part of the document was not read.")
    if has_candidate:
        return Score(SUPPORTED, "not stated, only suggested")
    return Score(ABSENT, "not in the document")


def _quote_score(name: str, raw: RawExtraction, document: Document) -> Score:
    reading = getattr(raw, name)
    match = evidence.find(reading, document)
    if match is Match.NOT_FOUND:
        if document.has_images:
            return Score(UNSURE, "The quoted words were seen only in the page image.")
        return Score(WRONG, "The quoted words are not in the document.")
    if not _supports(name, reading.quote, raw, document):
        return Score(WRONG, "The quoted words do not contain this value.")
    return Score(*MATCH_SCORES[match])


def _supports(name: str, quote: str, raw: RawExtraction, document: Document) -> bool:
    value = getattr(raw, name).value
    match name:
        case "amount" | "schedule_impact_days":
            return evidence.supports_figure(quote, abs(value))
        case "date":
            return evidence.supports_date(quote, value)
        case "contract_number" | "change_order_number":
            return evidence.supports_identifier(quote, value)
        case "project_name":
            return evidence.supports_name(quote, value)
        case "requested_by":  # the name may be on another line, such as an email signature
            whole = "\n".join(f"{page.text}\n{page.ocr_text or ''}" for page in document.pages)
            return evidence.supports_name(whole, value)
        case _:
            return True


def _is_labelled_requester(quote: str, value: str) -> bool:
    labelled = any(evidence.contains(quote, label) for label in REQUESTER_LABEL)
    return labelled and evidence.supports_name(quote, value)
