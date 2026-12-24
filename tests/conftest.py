"""Builders for a clean, fully consistent order. Each test then changes one thing."""

import datetime
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx2 as httpx
from openai import APIStatusError

from change_order.document import Document, Page
from change_order.models import RawExtraction

TODAY = datetime.date(2025, 6, 1)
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


def change_reading(figure: str | None, direction: str, quote: str) -> dict[str, Any]:
    item = reading(None, quote)
    del item["value"]
    return {**item, "figure": figure, "direction": direction}


def signature_block(
    party: str, state: str, required: str = "yes", fits: str = "yes"
) -> dict[str, Any]:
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
        "amount": change_reading("1250.00", "decrease", "Deduct from the contract: ($1,250.00)"),
        "schedule_impact_days": change_reading(
            "5", "increase", "Contract time is increased by 5 days."
        ),
        "signature_blocks": [
            signature_block("owner_side", "blank"),
            signature_block("contractor", "blank"),
        ],
        "approval_statement": None,
        "approval_status": reading("pending", "Owner:"),
        "contract_sum_before": {
            "quote": "Contract sum before this change: $50,000.00",
            "page": 1,
            "figure": "50000.00",
        },
        "contract_sum_after": {
            "quote": "New contract sum: $48,750.00",
            "page": 1,
            "figure": "48750.00",
        },
        "contract_date": {"quote": "", "page": 0, "value": None},
    }


def build_extraction(**changes: Any) -> RawExtraction:
    """build_extraction(amount={"figure": "9"}) merges changes into the clean reply."""
    reply = clean_reply()
    for field, new in changes.items():
        old = reply[field]
        reply[field] = {**old, **new} if isinstance(old, dict) and isinstance(new, dict) else new
    return RawExtraction.model_validate_json(json.dumps(reply))


def plain_text(text: str = TEXT) -> Document:
    return Document((Page(1, text),))


def pdf(text: str = TEXT, ocr: str | None = TEXT, image: bytes | None = b"jpeg") -> Document:
    return Document((Page(1, text, image, ocr),), pdf_path=Path("x.pdf"))


class FakeClient:
    """Replays replies in order: text, (text, finish_reason), an HTTP error code, an
    exception to raise, or any other object to return as it is."""

    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        self.base_url = httpx.URL("https://llm.example/v1/")
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **request: Any) -> Any:
        self.requests.append({**request, "messages": list(request["messages"])})
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            response = httpx.Response(reply, request=httpx.Request("POST", self.base_url))
            raise APIStatusError("rejected", response=response, body=None)
        if isinstance(reply, Exception):
            raise reply
        if not isinstance(reply, str | tuple):
            return reply
        text, reason = reply if isinstance(reply, tuple) else (reply, "stop")
        message = SimpleNamespace(content=text)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=reason)])
