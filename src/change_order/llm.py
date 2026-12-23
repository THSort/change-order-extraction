"""Asks an OpenAI-compatible model to read a document. The only module that uses the network.

"OpenAI-compatible" covers endpoints with very different abilities. The request therefore
starts with everything we want and steps down when the endpoint rejects it.
"""

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from openai import APIConnectionError, APIStatusError, OpenAI
from pydantic import ValidationError

from .document import Document
from .models import RawExtraction

PROMPT = files(__package__).joinpath("prompt.md").read_text(encoding="utf-8")
PROMPT_VERSION = hashlib.sha256(PROMPT.encode()).hexdigest()[:8]  # recorded with each evaluation
SCHEMA = RawExtraction.model_json_schema()
TIMEOUT_SECONDS = 300
REPAIR_TOKENS = 16_000
REQUEST_REJECTED = {400, 413, 422}


class LLMError(Exception):
    """The model could not be used. The message is shown to the user as is."""


@dataclass(frozen=True)
class Attempt:
    strict_schema: bool
    images: bool


ATTEMPTS = (Attempt(True, True), Attempt(False, True), Attempt(False, False))


def extract(
    client: OpenAI, model: str, document: Document, warn: Callable[[str], None]
) -> tuple[RawExtraction, Document]:
    """Return the reading, and the document as the model saw it (perhaps without images)."""
    rejected: APIStatusError | None = None
    for attempt in ATTEMPTS:
        if attempt == ATTEMPTS[-1]:
            if not document.has_images:
                break
            warn("The endpoint did not accept page images; signatures and marks were not read.")
            document = document.without_images()
        try:
            return _ask(client, model, document, attempt.strict_schema), document
        except APIStatusError as error:
            if error.status_code not in REQUEST_REJECTED:
                raise LLMError(_explain(error, model, client)) from None
            rejected = rejected or error
        except APIConnectionError:
            raise LLMError(f"Could not reach {client.base_url}. Check LLM_BASE_URL.") from None
    assert rejected is not None
    raise LLMError(_explain(rejected, model, client))


def _ask(client: OpenAI, model: str, document: Document, strict_schema: bool) -> RawExtraction:
    """One request, plus one repair if the reply is cut off or malformed."""
    system = PROMPT
    options: dict[str, Any] = {}
    if strict_schema:
        schema = {"name": "change_order", "strict": True, "schema": SCHEMA}
        options["response_format"] = {"type": "json_schema", "json_schema": schema}
    else:
        system += (
            f"\n\nReply with only a JSON object that follows this schema:\n{json.dumps(SCHEMA)}"
        )
    messages: list[Any] = [
        {"role": "system", "content": system},
        {"role": "user", "content": _page_parts(document)},
    ]
    problem = ""
    for _ in range(2):
        response = client.chat.completions.create(model=model, messages=messages, **options)
        if not response.choices:
            raise LLMError("The endpoint returned an empty reply.")
        reply = response.choices[0].message.content or ""
        try:
            return RawExtraction.model_validate_json(_strip_fence(reply))
        except ValidationError as error:
            details = error.errors(include_url=False, include_input=False, include_context=False)
            problem = "; ".join(f"{'.'.join(map(str, d['loc']))}: {d['msg']}" for d in details[:5])
        if response.choices[0].finish_reason == "length":
            options["max_completion_tokens"] = REPAIR_TOKENS
        if reply:
            messages.append({"role": "assistant", "content": reply})
        messages.append(
            {
                "role": "user",
                "content": f"That reply was invalid ({problem}). Send all of it again.",
            }
        )
    raise LLMError(f"The model's reply was invalid twice: {problem}")


def _page_parts(document: Document) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for page in document.pages:
        parts.append({"type": "text", "text": f"=== Page {page.number}: text ===\n{page.text}"})
        if page.image:
            data = base64.b64encode(page.image).decode("ascii")
            url = f"data:image/jpeg;base64,{data}"
            parts.append({"type": "text", "text": f"=== Page {page.number}: image ==="})
            parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


def _strip_fence(reply: str) -> str:
    """Without a strict schema, models often wrap JSON in a Markdown code fence."""
    start, end = reply.find("{"), reply.rfind("}")
    return reply[start : end + 1] if 0 <= start < end else reply


def _explain(error: APIStatusError, model: str, client: OpenAI) -> str:
    host = client.base_url.host
    match error.status_code:
        case 401 | 403:
            return f"{host} refused the key. Check LLM_API_KEY and LLM_BASE_URL."
        case 404:
            return f'Model "{model}" is not available at {host}. Set LLM_MODEL to one it offers.'
        case 429:
            return f"{host} is rate limiting or the account is out of credit. Try again later."
        case code:
            return f"{host} returned HTTP {code}: {error.message[:300]}"
