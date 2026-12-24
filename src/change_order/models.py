"""Typed shapes: what the model reads, and what the tool prints.

The reading models suit strict structured output, which accepts only part of JSON Schema: every
field is required, and there are no numeric limits. Only answers can be null. Notes and quotes
use "" and page 0 instead, because some models reject a schema with many nullable fields.
Values are parsed here, so a malformed reply fails at once and later code never sees it.
"""

import datetime
import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

Status = Literal["approved", "pending", "rejected"]
Direction = Literal["increase", "decrease", "none", "unclear"]
PLAIN_NUMBER = re.compile(r"[0-9]{1,15}(?:\.[0-9]{1,6})?")  # no exponents, and a sane length


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _require_plain_number(text: str) -> str:
    if not PLAIN_NUMBER.fullmatch(text):
        raise ValueError("must be a plain non-negative number such as 1250.00")
    return text


Figure = Annotated[str, AfterValidator(_require_plain_number)]


class Citation(StrictModel):
    """Exact words on a page. Declared first so the model copies before it interprets."""

    quote: str
    page: int


class Reading(Citation):
    seen_as: Literal["typed", "handwritten", "mark"]
    issue: Literal["none", "illegible", "conflicting", "role_resolved", "inferred_only"]
    issue_note: str


class TextReading(Reading):
    value: str | None


class DateReading(Reading):
    value: datetime.date | None


class StatusReading(Reading):
    value: Status | None


class ChangeReading(Reading):
    """A printed figure and its direction, kept apart so that code applies the sign."""

    figure: Figure | None
    direction: Direction

    @property
    def value(self) -> Decimal | None:
        if self.figure is None:
            return None
        return -Decimal(self.figure) if self.direction == "decrease" else Decimal(self.figure)


FieldReading = TextReading | DateReading | StatusReading | ChangeReading


class FigureFact(Citation):
    """A supporting figure used only by the checks, never printed."""

    figure: Figure | None

    @property
    def value(self) -> Decimal | None:
        return None if self.figure is None else Decimal(self.figure)


class DateFact(Citation):
    value: datetime.date | None


class SignatureBlock(StrictModel):
    label: str
    page: int
    party: Literal["owner_side", "contractor", "designer", "other", "unclear"]
    state: Literal["signed", "blank", "unclear"]
    signer: str
    required: Literal["yes", "no", "unclear"]
    signer_fits_block: Literal["yes", "no", "unclear"]


class ApprovalStatement(Citation):
    kind: Literal["final", "recommendation_or_internal", "other_order"]


class RawExtraction(StrictModel):
    """The model's complete reply for one document."""

    is_change_order: bool
    has_multiple_governing_orders: bool
    project_name: TextReading
    contract_number: TextReading
    change_order_number: TextReading
    date: DateReading
    requested_by: TextReading
    description: TextReading
    amount: ChangeReading
    schedule_impact_days: ChangeReading
    signature_blocks: list[SignatureBlock]
    approval_statement: ApprovalStatement | None
    approval_status: StatusReading
    contract_sum_before: FigureFact
    contract_sum_after: FigureFact
    contract_date: DateFact


Confidence = Annotated[
    float,
    Field(
        ge=0,
        le=1,
        description="Review-priority score for this answer, including null. Not a probability.",
    ),
]


class TextField(StrictModel):
    value: str | None
    confidence: Confidence


class DateField(StrictModel):
    value: datetime.date | None = Field(description="The order's own date, YYYY-MM-DD.")
    confidence: Confidence


class AmountField(StrictModel):
    value: float | None = Field(description="Net change. Increase positive, decrease negative.")
    confidence: Confidence


class DaysField(StrictModel):
    value: int | None = Field(description="As printed. 0 means stated as unchanged.")
    confidence: Confidence


class StatusField(StrictModel):
    value: Status | None
    confidence: Confidence


class ChangeOrder(StrictModel):
    """One construction change order. A field that is not in the document is null."""

    project_name: TextField
    contract_number: TextField
    change_order_number: TextField
    date: DateField
    requested_by: TextField
    description: TextField
    amount: AmountField
    schedule_impact_days: DaysField
    approval_status: StatusField
    needs_review: bool = Field(description="True if a check failed or a confidence is low.")


FIELDS = tuple(name for name in ChangeOrder.model_fields if name != "needs_review")
