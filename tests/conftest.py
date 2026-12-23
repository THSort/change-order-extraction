"""Builders for a clean, fully consistent order. Each test then changes one thing."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from change_order.document import Document, Page
from change_order.models import RawExtraction

TEXT = """CHANGE ORDER
Project: Mill Creek Culvert Repair
Contract No: 0042-B
Change Order Number: 4
Date: March 18, 2025
Requested by: Alder Civil LLC
Description: Omit the temporary fence.
Contract sum before this change: $50,000.00
Deduct from the contract: ($1,250.00)
New contract sum: $48,750.00
Contract time is increased by 5 days.
Owner: ____________   Contractor: ____________
"""


def reading(value: Any, quote: str, **changes: Any) -> dict[str, Any]:
    base = {"quote": quote, "page": 1 if quote else 0, "seen_as": "typed", "issue": "none"}
    return {**base, "issue_note": "", "value": value, **changes}


def change(figure: str | None, direction: str, quote: str) -> dict[str, Any]:
    item = reading(None, quote)
    del item["value"]
    return {**item, "figure": figure, "direction": direction}


def block(party: str, state: str, required: str = "yes", fits: str = "yes") -> dict[str, Any]:
    return {
        "label": party, "page": 1, "party": party, "state": state, "signer": "",
        "required": required, "signer_fits_block": fits,
    }  # fmt: skip


def clean_reply() -> dict[str, Any]:
    return {
        "is_change_order": True,
        "has_multiple_governing_orders": False,
        "project_name": reading("Mill Creek Culvert Repair", "Project: Mill Creek Culvert Repair"),
        "contract_number": reading("0042-B", "Contract No: 0042-B"),
        "change_order_number": reading("4", "Change Order Number: 4"),
        "date": reading("2025-03-18", "Date: March 18, 2025"),
        "requested_by": reading("Alder Civil LLC", "Requested by: Alder Civil LLC"),
        "description": reading("Omits the fence.", "Description: Omit the temporary fence."),
        "amount": change("1250.00", "decrease", "Deduct from the contract: ($1,250.00)"),
        "schedule_impact_days": change("5", "increase", "Contract time is increased by 5 days."),
        "signature_blocks": [block("owner_side", "blank"), block("contractor", "blank")],
        "approval_statement": None,
        "approval_status": reading("pending", "Owner:"),
        "contract_sum_before": {"quote": "", "page": 1, "figure": "50000.00"},
        "contract_sum_after": {"quote": "", "page": 1, "figure": "48750.00"},
        "contract_date": {"quote": "", "page": 0, "value": None},
    }


Build = Callable[..., RawExtraction]


@pytest.fixture
def build() -> Build:
    """build(amount={"figure": "9"}) merges changes into the clean reply."""

    def _build(**changes: Any) -> RawExtraction:
        reply = copy.deepcopy(clean_reply())
        for name, new in changes.items():
            old = reply[name]
            reply[name] = {**old, **new} if isinstance(old, dict) and isinstance(new, dict) else new
        return RawExtraction.model_validate_json(json.dumps(reply))

    return _build


@pytest.fixture
def pasted() -> Document:
    return Document((Page(1, TEXT),))


def pdf(text: str = TEXT, ocr: str | None = TEXT, image: bytes | None = b"jpeg") -> Document:
    return Document((Page(1, text, image, ocr),), source=Path("x.pdf"))
