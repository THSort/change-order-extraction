"""Typed shapes: what the model reads, and what the tool prints.

The reading models suit strict structured output, which accepts only part of JSON Schema: every
field is required, and there are no numeric limits. Only answers can be null. Notes and quotes
use "" and page 0 instead, because some models reject a schema with many nullable fields.
Values are parsed here, so a malformed reply fails at once and later code never sees it.
"""

import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

Status = Literal["approved", "pending", "rejected"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _check_figure(text: str) -> str:
    try:
        valid = Decimal(text).is_finite() and Decimal(text) >= 0
    except InvalidOperation:
        valid = False
    if not valid:
        raise ValueError("must be a plain non-negative number such as 1250.00")
    return text


Figure = Annotated[str, AfterValidator(_check_figure)]


# --- What the model reads -------------------------------------------------------------------


class Citation(Strict):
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
    direction: Literal["increase", "decrease", "none", "unclear"]

    @property
    def value(self) -> Decimal | None:
        if self.figure is None:
            return None
        return -Decimal(self.figure) if self.direction == "decrease" else Decimal(self.figure)


class FigureFact(Citation):
    """A supporting figure used only by the checks, never printed."""

    figure: Figure | None

    @property
    def value(self) -> Decimal | None:
        return None if self.figure is None else Decimal(self.figure)


class DateFact(Citation):
    value: datetime.date | None


class SignatureBlock(Strict):
    label: str
    page: int
    party: Literal["owner_side", "contractor", "designer", "other", "unclear"]
    state: Literal["signed", "blank", "unclear"]
    signer: str
    required: Literal["yes", "no", "unclear"]
    signer_fits_block: Literal["yes", "no", "unclear"]


class ApprovalStatement(Citation):
    kind: Literal["final", "recommendation_or_internal", "other_order"]


class RawExtraction(Strict):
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

    @model_validator(mode="after")
    def _days_are_whole(self) -> "RawExtraction":
        days = self.schedule_impact_days.value
        if days is not None and days % 1:
            raise ValueError("schedule_impact_days.figure must be a whole number")
        return self


# --- What the tool prints -------------------------------------------------------------------

Confidence = Annotated[
    float,
    Field(
        ge=0,
        le=1,
        description="Review-priority score for this answer, including null. Not a probability.",
    ),
]


class TextField(Strict):
    value: str | None
    confidence: Confidence


class DateField(Strict):
    value: datetime.date | None = Field(description="The order's own date, YYYY-MM-DD.")
    confidence: Confidence


class AmountField(Strict):
    value: float | None = Field(description="Net change. Increase positive, decrease negative.")
    confidence: Confidence


class DaysField(Strict):
    value: int | None = Field(description="As printed. 0 means stated as unchanged.")
    confidence: Confidence


class StatusField(Strict):
    value: Status | None
    confidence: Confidence


class ChangeOrder(Strict):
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
