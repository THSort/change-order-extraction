"""Decides what the signatures and wording of a document show about its approval."""

import re

from .choices import Options, has_box, named_options, ticked_option
from .document import Document
from .evidence import printed_lines
from .models import Citation, RawExtraction, SignatureBlock, Status

DECISION_OPTIONS: Options[Status] = {
    "approved": frozenset("approve approved accept accepted".split()),
    "rejected": frozenset("reject rejected decline declined deny denied disapproved".split()),
    "pending": frozenset(["pending"]),
}
APPROVAL_WORDING = re.compile(
    r"\b(?:approved|approves|approval (?:was |is )?(?:given|granted)|accepted|authorized"
    r"|executed|ratified|adopted|passed|carried)\b",
    re.IGNORECASE,
)
REJECTION_WORDING = re.compile(
    r"\b(?:rejected|rejects|declined|denied|disapproved|refused)\b", re.IGNORECASE
)
NOT_APPROVED = re.compile(r"\bnot (?:been )?(?:approved|accepted)\b", re.IGNORECASE)
DECIDED = (
    r"(?:approved|accepted|authorized|executed|ratified|adopted|rejected|declined|denied|refused)"
)
# A decision that is negated, still to come, conditional, or a label with nothing after it.
DECISION_WITHHELD = re.compile(
    r"\b(?:not|never|until|unless|if|when|once|pending|awaiting|unapproved"
    r"|to be|(?:must|shall|should|will|would|may|can)(?:\W+\w+){0,2}?\W+be)\b"
    rf"(?:\W+\w+){{0,3}}?\W+{DECIDED}\b"
    rf"|\b{DECIDED}\b(?:\W+\w+){{0,6}}?\W+"
    r"(?:subject to|as to|contingent|conditional(?:ly)?|provided|pending|if|once|until|unless"
    r"|(?<!based )upon)\b"
    rf"|\b{DECIDED}(?:\s+by(?:\s+(?:the\s+)?\w+)?)?\s*:\s*(?:_|\w+\s*:|$)"
    rf"|\b{DECIDED}\s+by\s*(?:_|$)",
    re.IGNORECASE,
)


def is_fully_signed(extraction: RawExtraction) -> bool:
    needed = [block for block in extraction.signature_blocks if block.required != "no"]
    owner_signed = any(block.party == "owner_side" and block.state == "signed" for block in needed)
    return owner_signed and all(block.state == "signed" for block in needed)


def is_required_but_blank(block: SignatureBlock) -> bool:
    return block.state == "blank" and block.required == "yes"


def is_signer_doubtful(block: SignatureBlock) -> bool:
    return block.state == "signed" and block.signer_fits_block != "yes"


def is_signature_printed(block: SignatureBlock, document: Document) -> bool:
    """A signer's name right after the block's label or an e-signature mark such as "/s/"."""
    label, signer = block.label.strip(" :"), block.signer.strip()
    if not label or not signer:
        return False
    mark = rf"(?:\b{re.escape(label)}|/s/|\bsigned(?: by)?|\bsignature)"
    signature = re.compile(rf"{mark}[\s:]*{re.escape(signer)}(?!\w)", re.IGNORECASE)
    return any(signature.search(page.best_text) for page in document.pages)


def has_typed_approval(extraction: RawExtraction, document: Document) -> bool:
    """A typed final approval that is really printed, on the page the status was read from."""
    statement, status = extraction.approval_statement, extraction.approval_status
    if statement is None or statement.kind != "final" or statement.page != status.page:
        return False
    is_typed = status.seen_as == "typed"
    is_printed_tick = status.seen_as == "mark" and has_box(statement.quote)
    return (is_typed or is_printed_tick) and _printed_decision(statement, document) == "approved"


def is_rejection_printed(extraction: RawExtraction, document: Document) -> bool:
    return _printed_decision(extraction.approval_status, document) == "rejected"


def _printed_decision(citation: Citation, document: Document) -> Status | None:
    """What the quoted lines decide as printed, because a quote can leave out a condition."""
    decisions = {_stated_decision(line) for line in printed_lines(citation, document)}
    return decisions.pop() if len(decisions) == 1 else None


def _stated_decision(text: str) -> Status | None:
    text = NOT_APPROVED.sub("rejected", text)
    if has_box(text) or len(named_options(text, DECISION_OPTIONS)) > 1:
        return ticked_option(text, DECISION_OPTIONS)
    if DECISION_WITHHELD.search(text):
        return None
    if REJECTION_WORDING.search(text):
        return "rejected"
    return "approved" if APPROVAL_WORDING.search(text) else None
