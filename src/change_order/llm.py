"""Asks an OpenAI-compatible model to read a document. The only module that uses the network.

"OpenAI-compatible" covers endpoints with very different abilities. The request therefore
starts with everything we want and steps down when the endpoint rejects it.
"""

import base64
import hashlib
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files
from typing import Any
from urllib.parse import urlsplit

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, OpenAIError
from pydantic import ValidationError

from .document import Document
from .models import RawExtraction

PROMPT = files(__package__).joinpath("prompt.md").read_text(encoding="utf-8")
SCHEMA = RawExtraction.model_json_schema()
# Recorded with each evaluation, because a change to either one can change the answers.
PROMPT_VERSION = hashlib.sha256((PROMPT + json.dumps(SCHEMA)).encode()).hexdigest()[:8]

DEFAULT_BASE_URL = "https://api.anthropic.com/v1/"
DEFAULT_MODELS = {"api.anthropic.com": "claude-opus-5-6", "api.openai.com": "gpt-6.3-astra"}
TIMEOUT_SECONDS = 180  # for each try; the client tries three times
MAX_REPLIES = 2
REPAIR_MAX_TOKENS = 16_000
MAX_PROBLEMS_SHOWN = 5
REJECTED_STATUS_CODES = {400, 413, 422}


class SetupError(Exception):
    """The environment is not configured. The message is shown to the user as is."""


class LLMError(Exception):
    """The model could not be used. The message is shown to the user as is."""


@dataclass(frozen=True)
class Attempt:
    strict_schema: bool
    images: bool


ATTEMPTS = (
    Attempt(strict_schema=True, images=True),
    Attempt(strict_schema=False, images=True),
    Attempt(strict_schema=False, images=False),
)


def create_client() -> tuple[OpenAI, str]:
    """The client and the name of the model to use, from the environment."""
    key = os.environ.get("LLM_API_KEY")
    if not key:
        raise SetupError("LLM_API_KEY is not set. See .env.example.")
    base_url = os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL
    host = urlsplit(base_url).hostname or base_url
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODELS.get(host)
    if not model:
        raise SetupError(f"Set LLM_MODEL to a model that {host} offers.")
    return OpenAI(api_key=key, base_url=base_url, timeout=TIMEOUT_SECONDS), model


def extract(
    client: OpenAI, model: str, document: Document, warn: Callable[[str], None]
) -> tuple[RawExtraction, Document]:
    """Return the reading, and the document as the model saw it (perhaps without images)."""
    try:
        return _extract_with_fallbacks(client, model, document, warn)
    except APIStatusError as error:
        raise LLMError(_describe_http_error(error, model, client)) from None
    except APITimeoutError:
        raise LLMError(f"{client.base_url.host} took too long to answer. Try again.") from None
    except APIConnectionError:
        raise LLMError(f"Could not reach {client.base_url}. Check LLM_BASE_URL.") from None
    except (OpenAIError, ValueError) as error:
        reason = type(error).__name__  # the message itself could contain the key
        raise LLMError(
            f"The request to {client.base_url} failed ({reason}). "
            "Check LLM_API_KEY and LLM_BASE_URL."
        ) from None


def _extract_with_fallbacks(
    client: OpenAI, model: str, document: Document, warn: Callable[[str], None]
) -> tuple[RawExtraction, Document]:
    first_rejection: APIStatusError | None = None
    for attempt in ATTEMPTS:
        if not attempt.images:
            if not document.has_images:
                break
            document = document.without_images()
        try:
            extraction = _request_extraction(client, model, document, attempt.strict_schema)
        except APIStatusError as error:
            if error.status_code not in REJECTED_STATUS_CODES:
                raise
            first_rejection = first_rejection or error
            continue
        if not attempt.images:
            warn("The endpoint did not accept page images; signatures and marks were not read.")
        return extraction, document
    assert first_rejection is not None
    raise first_rejection


def _request_extraction(
    client: OpenAI, model: str, document: Document, strict_schema: bool
) -> RawExtraction:
    """One request, plus one repair if the reply is cut off or malformed."""
    request = _build_request(document, strict_schema)
    problems = ""
    for _ in range(MAX_REPLIES):
        response = client.chat.completions.create(model=model, **request)
        reply, was_cut_off = _read_reply(response)
        try:
            return RawExtraction.model_validate_json(_extract_json_object(reply))
        except ValidationError as error:
            problems = _describe_problems(error)
        if was_cut_off:
            request["max_completion_tokens"] = REPAIR_MAX_TOKENS
        request["messages"] += _repair_messages(reply, problems)
    raise LLMError(f"The model's reply was invalid twice: {problems}")


def _build_request(document: Document, strict_schema: bool) -> dict[str, Any]:
    user_message = {"role": "user", "content": _page_parts(document)}
    if strict_schema:
        schema = {"name": "change_order", "strict": True, "schema": SCHEMA}
        return {
            "messages": [{"role": "system", "content": PROMPT}, user_message],
            "response_format": {"type": "json_schema", "json_schema": schema},
        }
    instructions = f"Reply with only a JSON object that follows this schema:\n{json.dumps(SCHEMA)}"
    system_message = {"role": "system", "content": f"{PROMPT}\n\n{instructions}"}
    return {"messages": [system_message, user_message]}


def _page_parts(document: Document) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for page in document.pages:
        text = f"=== Page {page.number}: text ===\n{page.best_text}"
        parts.append({"type": "text", "text": text})
        if page.image:
            data = base64.b64encode(page.image).decode("ascii")
            url = f"data:image/jpeg;base64,{data}"
            parts.append({"type": "text", "text": f"=== Page {page.number}: image ==="})
            parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


def _read_reply(response: Any) -> tuple[str, bool]:
    """The reply's text, and whether it was cut off. Some endpoints return other shapes."""
    try:
        choice = response.choices[0]
        return choice.message.content or "", choice.finish_reason == "length"
    except (AttributeError, IndexError, TypeError):
        raise LLMError("The endpoint did not return a chat reply. Check LLM_BASE_URL.") from None


def _extract_json_object(reply: str) -> str:
    """Without a strict schema, models often wrap JSON in a Markdown code fence."""
    start, end = reply.find("{"), reply.rfind("}")
    return reply[start : end + 1] if 0 <= start < end else reply


def _describe_problems(error: ValidationError) -> str:
    details = error.errors(include_url=False, include_input=False, include_context=False)
    return "; ".join(
        f"{'.'.join(map(str, detail['loc']))}: {detail['msg']}"
        for detail in details[:MAX_PROBLEMS_SHOWN]
    )


def _repair_messages(reply: str, problems: str) -> list[dict[str, str]]:
    request = f"That reply was invalid ({problems}). Send all of it again."
    previous_reply = [{"role": "assistant", "content": reply}] if reply else []
    return [*previous_reply, {"role": "user", "content": request}]


def _describe_http_error(error: APIStatusError, model: str, client: OpenAI) -> str:
    host = client.base_url.host
    match error.status_code:
        case 401 | 403:
            return f"{host} refused the key. Check LLM_API_KEY and LLM_BASE_URL."
        case 404:
            return f'Model "{model}" is not available at {host}. Check LLM_MODEL and LLM_BASE_URL.'
        case 429:
            return f"{host} is rate limiting or the account is out of credit. Try again later."
        case code:
            return f"{host} returned HTTP {code}: {error.message[:300]}"
