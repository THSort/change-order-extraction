"""Validation rules. Each returns the issues it finds, and none ever changes a value.

An issue always sends the document to review. Its max_confidence caps the score of its field:
UNSURE when the field may be right and something else wrong, WRONG when the value itself is
implausible.
"""

import datetime
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal

from .approval import (
    has_typed_approval,
    is_fully_signed,
    is_required_but_blank,
    is_signature_printed,
    is_signer_doubtful,
)
from .dates import follows_date_order
from .direction import (
    is_zero_stated,
    printed_amount_direction,
    printed_days_direction,
    prints_time_change,
)
from .document import Document
from .evidence import Match, match_quote, printed_statements
from .models import ChangeReading, Direction, FigureFact, RawExtraction
from .values import supports_amount, supports_identifier

UNSURE = 0.60
WRONG = 0.30

REQUIRED_FIELDS = (
    "project_name", "change_order_number", "date", "description", "amount", "approval_status"
)  # fmt: skip
MONEY_TOLERANCE = Decimal("0.01")
EARLIEST_DATE = datetime.date(1990, 1, 1)
MAX_DAYS_AHEAD = 60
MIN_DAYS, MAX_DAYS = -365, 1825

LABELLED_CONTRACT_NUMBER = re.compile(
    r"\b(?:sub)?(?:contract|agreement)[ \t]*(?:no\b\.?|number|num\b\.?|#)[ \t]*+[:#]?+[ \t]*+"
    r"(?!\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b)(?!(?:p?co|bid|rf[bpq]|po)\b)(?=\S*\d)",
    re.IGNORECASE,
)
CONTRACT_NUMBER_LABEL = (
    r"\b(?:sub)?(?:contract|agreement)"
    r"(?:\W+(?:agreement|no|num|number|id|ref|reference|code|po|owner))*\W*"
)
REQUESTER_LABELS = ("requested by", "requester", "requesting party", "proposed by", "ordered by")
NAMED_REQUESTER = re.compile(
    rf"\b(?:{'|'.join(REQUESTER_LABELS)})[ \t]*:[ \t]*(?!(?:n/?a|none|tbd)\b)"
    r"[^\W_][^\n:]*?(?=[ \t]{2}|\n|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    field: str | None = None
    max_confidence: float = WRONG
    page: int = 0


def run_checks(extraction: RawExtraction, document: Document, today: datetime.date) -> list[Issue]:
    return [
        *_check_document(extraction, document),
        *_check_required_fields(extraction),
        *_check_missed_labels(extraction, document),
        *_check_contract_number_label(extraction),
        *_check_date(extraction, document, today),
        *_check_totals(extraction),
        *_check_amount_range(extraction),
        *_check_amount_direction(extraction, document),
        *_check_days_range(extraction),
        *_check_days_direction(extraction, document),
        *_check_signatures(extraction, document),
        *_check_signatures_in_text(extraction, document),
        *_check_approval_status(extraction, document),
    ]


def _check_document(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    if not extraction.is_change_order:
        yield Issue("not_a_change_order", "This does not look like a change order.")
    if extraction.has_multiple_governing_orders:
        yield Issue("several_orders", "The file holds several change orders; only one is reported.")
    if document.truncated:
        yield Issue("input_truncated", "The document is too long, so part of it was not read.")
    for page in document.unread_pages:
        yield Issue("page_unread", "This page could not be read.", page=page.number)


def _check_required_fields(extraction: RawExtraction) -> Iterator[Issue]:
    for field in REQUIRED_FIELDS:
        if getattr(extraction, field).value is None:
            message = f"No {field} was found, and every order should have one."
            yield Issue("missing_value", message, field, UNSURE)


def _check_missed_labels(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    """A null is wrong if the document prints a value for it. A blank label is a correct null."""
    prints_value: dict[str, Callable[[str], object]] = {
        "contract_number": LABELLED_CONTRACT_NUMBER.search,
        "requested_by": NAMED_REQUESTER.search,
        "schedule_impact_days": lambda text: any(map(prints_time_change, text.splitlines())),
    }
    for field, is_printed in prints_value.items():
        if getattr(extraction, field).value is not None:
            continue
        page = next((page for page in document.pages if is_printed(page.best_text)), None)
        if page:
            message = f"The page seems to print a {field}, but none was extracted."
            yield Issue("label_missed", message, field, UNSURE, page.number)


def _check_contract_number_label(extraction: RawExtraction) -> Iterator[Issue]:
    reading = extraction.contract_number
    if reading.value and not supports_identifier(
        reading.quote, reading.value, CONTRACT_NUMBER_LABEL
    ):
        message = f'"{reading.value}" has no contract number label directly before it.'
        yield Issue("wrong_number_label", message, "contract_number", UNSURE, reading.page)


def _check_date(
    extraction: RawExtraction, document: Document, today: datetime.date
) -> Iterator[Issue]:
    date, quote, page = extraction.date.value, extraction.date.quote, extraction.date.page
    if date is None:
        return
    if not EARLIEST_DATE <= date <= today + datetime.timedelta(days=MAX_DAYS_AHEAD):
        message = f"The order date {date} is implausible."
        yield Issue("date_out_of_range", message, "date", page=page)
    contract_date = extraction.contract_date.value
    if contract_date and date < contract_date:
        message = (
            f"The order is dated {date}, before its contract ({contract_date}). "
            "Which date is wrong?"
        )
        yield Issue("date_before_contract", message, "date", UNSURE, page)
    if not follows_date_order(quote, date, document):
        message = "The day and month may be swapped: other dates do not support this order."
        yield Issue("date_order_unclear", message, "date", UNSURE, page)


def _check_totals(extraction: RawExtraction) -> Iterator[Issue]:
    before, amount, after = _totals(extraction)
    if before is None or amount is None or after is None:
        return
    if _is_same_money(before + amount, after):
        return
    hint = " The opposite sign would fit." if _is_same_money(before - amount, after) else ""
    message = (
        f"{before:,} {'-' if amount < 0 else '+'} {abs(amount):,} = {before + amount:,}, "
        f"but {after:,} is printed.{hint} Is the change amount or the new total wrong?"
    )
    yield Issue("totals_mismatch", message, "amount", UNSURE, extraction.amount.page)


def _totals_add_up(extraction: RawExtraction) -> bool:
    before, amount, after = _totals(extraction)
    if before is None or amount is None or after is None:
        return False
    return _is_same_money(before + amount, after)


def _are_totals_printed(extraction: RawExtraction, document: Document) -> bool:
    totals = (extraction.contract_sum_before, extraction.contract_sum_after)
    return all(_is_total_printed(total, document) for total in totals)


def _is_total_printed(total: FigureFact, document: Document) -> bool:
    if total.value is None or match_quote(total, document) is Match.NOT_FOUND:
        return False
    statements = printed_statements(total, document)
    return all(supports_amount(statement, total.value) for statement in statements)


def _totals(extraction: RawExtraction) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    return (
        extraction.contract_sum_before.value,
        extraction.amount.value,
        extraction.contract_sum_after.value,
    )


def _is_same_money(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) <= MONEY_TOLERANCE


def _check_amount_range(extraction: RawExtraction) -> Iterator[Issue]:
    before, amount, after = _totals(extraction)
    page = extraction.amount.page
    if amount is None:
        return
    if amount != 0 and amount in (before, after):
        message = "The amount equals a contract total."
        yield Issue("amount_is_contract_total", message, "amount", page=page)
    if before is None:
        return
    makes_contract_negative = before + amount < 0
    exceeds_contract = amount > before > 0 and not _totals_add_up(extraction)
    if makes_contract_negative or exceeds_contract:
        message = "The amount is implausible for this contract."
        yield Issue("amount_out_of_range", message, "amount", page=page)


def _check_amount_direction(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    if not (_totals_add_up(extraction) and _are_totals_printed(extraction, document)):
        printed = printed_amount_direction(extraction.amount, document)
        yield from _compare_direction("amount", extraction.amount, printed, document)


def _check_days_range(extraction: RawExtraction) -> Iterator[Issue]:
    days, page = extraction.schedule_impact_days.value, extraction.schedule_impact_days.page
    if days is None:
        return
    if days % 1:
        message = f"{days} days cannot be given as a whole number, so null is printed."
        yield Issue("days_not_whole", message, "schedule_impact_days", page=page)
    if not MIN_DAYS <= days <= MAX_DAYS:
        message = f"A change of {days} days is implausible."
        yield Issue("days_out_of_range", message, "schedule_impact_days", page=page)


def _check_days_direction(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    reading = extraction.schedule_impact_days
    printed = printed_days_direction(reading, document)
    yield from _compare_direction("schedule_impact_days", reading, printed, document)


def _compare_direction(
    field: str, reading: ChangeReading, printed: Direction | None, document: Document
) -> Iterator[Issue]:
    if reading.value is None or (reading.value == 0 and is_zero_stated(reading, document)):
        return
    if printed is None:
        message = (
            f'It was read as "{reading.direction}", but the printed text does not confirm whether '
            "this is an increase or a decrease."
        )
        yield Issue("direction_unconfirmed", message, field, UNSURE, reading.page)
    elif printed != reading.direction:
        message = f'It was read as "{reading.direction}", but the text prints "{printed}".'
        yield Issue("direction_conflict", message, field, page=reading.page)


def _check_signatures(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    if extraction.approval_status.value is None:
        return
    if not document.is_plain_text and not document.has_images:
        message = "The page images were not read, so signatures are unseen."
        yield _approval_issue("signatures_not_seen", message, extraction.approval_status.page)
    for block in extraction.signature_blocks:
        if is_signer_doubtful(block):
            message = f'The signature under "{block.label}" may be another party\'s.'
            yield _approval_issue("signer_mismatch", message, block.page)
        if block.state == "unclear" and block.required != "no":
            message = f'It is unclear whether "{block.label}" is signed.'
            yield _approval_issue("signature_unclear", message, block.page)


def _check_signatures_in_text(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    """Pasted text cannot show ink, so a signature there needs a typed name or "/s/"."""
    is_approved = extraction.approval_status.value == "approved"
    if not (document.is_plain_text and is_approved) or has_typed_approval(extraction, document):
        return
    for block in extraction.signature_blocks:
        if block.state == "signed" and not is_signature_printed(block, document):
            message = f'The text does not show a signature for "{block.label}".'
            yield _approval_issue("signature_not_printed", message, block.page)


def _check_approval_status(extraction: RawExtraction, document: Document) -> Iterator[Issue]:
    status, page = extraction.approval_status.value, extraction.approval_status.page
    blocks = extraction.signature_blocks
    if status is None:
        return
    appears_approved = is_fully_signed(extraction) or has_typed_approval(extraction, document)
    unsigned = [block.label for block in blocks if is_required_but_blank(block)]
    has_doubtful_signer = any(map(is_signer_doubtful, blocks))

    if status == "approved" and unsigned:
        message = f"Read as approved, but unsigned: {', '.join(unsigned)}."
        yield _approval_issue("approval_unsupported", message, page, WRONG)
    elif status == "approved" and not appears_approved:
        message = "Read as approved without clear evidence."
        yield _approval_issue("approval_unsupported", message, page, WRONG)
    elif status != "approved" and appears_approved and not has_doubtful_signer:
        message = f"Read as {status}, but it appears approved."
        yield _approval_issue("approval_contradicted", message, page, WRONG)


def _approval_issue(code: str, message: str, page: int, max_confidence: float = UNSURE) -> Issue:
    return Issue(code, message, "approval_status", max_confidence, page)
