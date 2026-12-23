"""Validation rules. Each returns the issues it finds, and none ever changes a value.

An issue always sends the document to review. Its limit caps the confidence of the field:
UNSURE when the field may be right and something else wrong, WRONG when the value itself
is implausible.
"""

import datetime
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from .document import Document
from .evidence import words
from .models import ChangeReading, RawExtraction, SignatureBlock

UNSURE = 0.60
WRONG = 0.30

MONEY_TOLERANCE = Decimal("0.01")
EARLIEST_DATE = datetime.date(1990, 1, 1)
LATEST_DAYS_AHEAD = 60
DAYS_RANGE = (-365, 1825)
CRITICAL_FIELDS = ("project_name", "change_order_number", "amount", "approval_status")

INCREASE_WORDS = {"add", "added", "adds", "additional", "additive", "increase", "increased",
                  "increases", "extend", "extended", "extension"}  # fmt: skip
DECREASE_WORDS = {"deduct", "deducted", "deduction", "deductive", "credit", "decrease",
                  "decreased", "decreases", "reduce", "reduced", "reduction"}  # fmt: skip
UNCHANGED_WORDS = {"unchanged"}
TICK = r"(?:[✓✔☑☒]|\(\s*[xX]\s*\)|\[\s*[xX]\s*\]|_*\b[xX]\b_*)"
CONTRACT_LABEL = re.compile(
    r"\b(?:contract|agreement)\s*(?:no\b\.?|number|num\b\.?|#)\s*[:#]?\s*(?=\S*\d)", re.IGNORECASE
)
OTHER_NUMBER_LABEL = re.compile(
    r"\b(?:bid|rf[bpq]|project|proposal|quote|estimate|purchase order|p\.?o\.?|change order)\b",
    re.IGNORECASE,
)
NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})\b")


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    field: str | None = None
    limit: float = WRONG
    page: int = 0


def run_checks(raw: RawExtraction, document: Document, today: datetime.date) -> list[Issue]:
    return [
        *_check_document(raw, document),
        *_check_missing(raw),
        *_check_contract_number(raw, document),
        *_check_date(raw, document, today),
        *_check_amount(raw),
        *_check_days(raw),
        *_check_direction("amount", raw.amount, document, confirmed=_amount_is_confirmed(raw)),
        *_check_direction("schedule_impact_days", raw.schedule_impact_days, document),
        *_check_approval(raw, document),
    ]


def _check_document(raw: RawExtraction, document: Document) -> Iterator[Issue]:
    if not raw.is_change_order:
        yield Issue("not_a_change_order", "This does not look like a change order.")
    if raw.has_multiple_governing_orders:
        yield Issue("several_orders", "The file holds several change orders; only one is reported.")
    if document.truncated:
        yield Issue("input_truncated", "The document is too long, so part of it was not read.")
    for page in document.pages:
        if page.is_unread and not document.is_pasted:
            yield Issue("page_unread", "This page could not be read.", page=page.number)


def _check_missing(raw: RawExtraction) -> Iterator[Issue]:
    for name in CRITICAL_FIELDS:
        if getattr(raw, name).value is None:
            yield Issue(
                "missing_value",
                f"No {name} was found, and every order should have one.",
                name,
                UNSURE,
            )


def _check_contract_number(raw: RawExtraction, document: Document) -> Iterator[Issue]:
    reading = raw.contract_number
    if reading.value is None:
        for page in document.pages:
            if CONTRACT_LABEL.search(page.text):
                yield Issue(
                    "contract_number_missed",
                    "The page prints a contract number, but none was extracted.",
                    "contract_number", UNSURE, page.number,
                )  # fmt: skip
                return
    elif (
        reading.quote
        and OTHER_NUMBER_LABEL.search(reading.quote)
        and not re.search(r"contract|agreement", reading.quote, re.IGNORECASE)
    ):
        yield Issue(
            "wrong_number_label",
            f'"{reading.value}" is labelled as another kind of number.',
            "contract_number", page=reading.page,
        )  # fmt: skip


def _check_date(raw: RawExtraction, document: Document, today: datetime.date) -> Iterator[Issue]:
    date, page = raw.date.value, raw.date.page
    if date is None:
        return
    if not EARLIEST_DATE <= date <= today + datetime.timedelta(days=LATEST_DAYS_AHEAD):
        yield Issue(
            "date_out_of_range", f"The order date {date} is implausible.", "date", page=page
        )
    signed = raw.contract_date.value
    if signed and date < signed:
        yield Issue(
            "date_before_contract",
            f"The order is dated {date}, before its contract ({signed}). Which date is wrong?",
            "date", UNSURE, page,
        )  # fmt: skip
    if has_ambiguous_date(raw.date.quote) and _writes_day_first(document):
        yield Issue(
            "date_order_unclear",
            "The date could be day-first or month-first, and this document uses day-first.",
            "date", UNSURE, page,
        )  # fmt: skip


def has_ambiguous_date(quote: str) -> bool:
    found = NUMERIC_DATE.search(quote)
    if not found:
        return False
    return found[1] != found[2] and int(found[1]) <= 12 and int(found[2]) <= 12


def _writes_day_first(document: Document) -> bool:
    dates = [found for page in document.pages for found in NUMERIC_DATE.finditer(page.text)]
    return any(12 < int(found[1]) <= 31 and 1 <= int(found[2]) <= 12 for found in dates)


def _amount_is_confirmed(raw: RawExtraction) -> bool:
    before, amount, after = _totals(raw)
    if before is None or amount is None or after is None:
        return False
    return abs(before + amount - after) <= MONEY_TOLERANCE


def _totals(raw: RawExtraction) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    return raw.contract_sum_before.value, raw.amount.value, raw.contract_sum_after.value


def _check_amount(raw: RawExtraction) -> Iterator[Issue]:
    before, amount, after = _totals(raw)
    page = raw.amount.page
    if amount is None:
        return
    if before is not None and after is not None and not _amount_is_confirmed(raw):
        hint = " The opposite sign would fit." if before - amount == after else ""
        yield Issue(
            "totals_mismatch",
            f"{before:,} {'-' if amount < 0 else '+'} {abs(amount):,} = {before + amount:,}, "
            f"but {after:,} is printed.{hint} Is the change amount or the new total wrong?",
            "amount", UNSURE, page,
        )  # fmt: skip
    if amount != 0 and amount in (before, after):
        yield Issue(
            "amount_is_contract_total", "The amount equals a contract total.", "amount", page=page
        )
    if before is not None and (
        before + amount < 0 or (amount > before > 0 and not _amount_is_confirmed(raw))
    ):
        yield Issue(
            "amount_out_of_range", "The amount is implausible for this contract.", "amount",
            page=page,
        )  # fmt: skip


def _check_days(raw: RawExtraction) -> Iterator[Issue]:
    days = raw.schedule_impact_days.value
    if days is not None and not DAYS_RANGE[0] <= days <= DAYS_RANGE[1]:
        yield Issue(
            "days_out_of_range", f"A change of {days} days is implausible.",
            "schedule_impact_days", page=raw.schedule_impact_days.page,
        )  # fmt: skip


def _check_direction(
    field: str, reading: ChangeReading, document: Document, confirmed: bool = False
) -> Iterator[Issue]:
    """Finding "(increased) (decreased)" on a form does not show which one was chosen."""
    if reading.figure is None:
        return
    quote = reading.quote
    if field == "amount" and _prints_negative(quote, reading.figure):
        if reading.direction != "decrease":
            yield Issue(
                "direction_conflict", "The figure is printed as negative but was read otherwise.",
                field, page=reading.page,
            )  # fmt: skip
        return
    states_zero = Decimal(reading.figure) == 0 and "0" in words(quote)
    if confirmed or states_zero or _wording_confirms(reading, document):
        return
    yield Issue(
        "direction_unconfirmed",
        f"Only the page image shows whether this is an increase or a decrease; it was read as "
        f'"{reading.direction}".',
        field, UNSURE, reading.page,
    )  # fmt: skip


def _prints_negative(quote: str, figure: str) -> bool:
    signed = re.findall(r"(?:\(\s*-?\s*\$?|-\s?\$|(?<![\w-])-|\u2212)\s*([\d,]+(?:\.\d+)?)", quote)
    return any(Decimal(number.replace(",", "") or "0") == Decimal(figure) for number in signed)


def _wording_confirms(reading: ChangeReading, document: Document) -> bool:
    chosen = {
        "increase": INCREASE_WORDS, "decrease": DECREASE_WORDS, "none": UNCHANGED_WORDS,
        "unclear": set[str](),
    }[reading.direction]  # fmt: skip
    quote = reading.quote
    options = _printed_options(quote, document, reading.page)
    if options:
        pattern = "|".join(sorted(chosen, key=len, reverse=True))
        return bool(chosen) and any(
            re.search(rf"{TICK}\s*\(?(?:{pattern})\b", line, re.IGNORECASE) for line in options
        )
    if reading.direction == "none":
        return True  # evidence.supports_figure has the job of testing "no change" wording
    return bool(chosen & set(words(quote)))


def _printed_options(quote: str, document: Document, page_number: int) -> list[str]:
    """Lines that belong to the quote and print two or more competing directions."""
    lines = [quote]
    for page in document.pages:
        if page.number == page_number:
            lines += page.text.splitlines()
    wanted = set(words(quote))
    families = (INCREASE_WORDS, DECREASE_WORDS, UNCHANGED_WORDS)
    return [
        line
        for line in lines
        if sum(bool(family & set(words(line))) for family in families) >= 2
        and len(wanted & set(words(line))) >= min(3, len(wanted))
    ]


def _check_approval(raw: RawExtraction, document: Document) -> Iterator[Issue]:
    status, page = raw.approval_status.value, raw.approval_status.page
    if status is None:
        return

    def issue(code: str, message: str, limit: float = UNSURE) -> Issue:
        return Issue(code, message, "approval_status", limit, page)

    blocks = raw.signature_blocks
    signed = [block for block in blocks if block.state == "signed"]
    misplaced = [block for block in signed if block.signer_fits_block != "yes"]
    if document.source and not document.has_images:
        yield issue(
            "signatures_not_seen", "The page images were not read, so signatures are unseen."
        )
    for block in misplaced:
        yield issue(
            "signer_mismatch", f'The signature under "{block.label}" may be another party\'s.'
        )
    for block in blocks:
        if block.state == "unclear" and block.required != "no":
            yield issue("signature_unclear", f'It is unclear whether "{block.label}" is signed.')

    if status == "approved":
        blank = [block.label for block in blocks if _is_missing(block)]
        if blank:
            yield issue(
                "approval_unsupported",
                f"Read as approved, but unsigned: {', '.join(blank)}.",
                WRONG,
            )
        elif not has_typed_approval(raw) and not is_fully_signed(raw):
            yield issue("approval_unsupported", "Read as approved without clear evidence.", WRONG)
    elif not misplaced and (is_fully_signed(raw) or has_typed_approval(raw)):
        yield issue("approval_contradicted", f"Read as {status}, but it appears approved.", WRONG)


def _is_missing(block: SignatureBlock) -> bool:
    return block.state == "blank" and block.required == "yes"


def is_fully_signed(raw: RawExtraction) -> bool:
    required = [block for block in raw.signature_blocks if block.required != "no"]
    owner_signed = any(b.party == "owner_side" and b.state == "signed" for b in required)
    return owner_signed and all(b.state == "signed" for b in required)


def has_typed_approval(raw: RawExtraction) -> bool:
    """A typed final approval, cited as the reason for the status and not from an attachment."""
    statement = raw.approval_statement
    return (
        statement is not None
        and statement.kind == "final"
        and statement.page == raw.approval_status.page
        and raw.approval_status.seen_as == "typed"
    )
