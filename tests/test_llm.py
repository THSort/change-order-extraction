import json
from types import SimpleNamespace
from typing import Any

import httpx2 as httpx
import pytest
from conftest import clean_reply, pdf
from openai import APIStatusError

from change_order.llm import LLMError, extract

GOOD = json.dumps(clean_reply())


class FakeClient:
    """Replays replies in order: text, (text, finish_reason), or an HTTP error code."""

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
        text, reason = reply if isinstance(reply, tuple) else (reply, "stop")
        message = SimpleNamespace(content=text)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=reason)])


def run(client: FakeClient) -> tuple[Any, Any, list[str]]:
    warnings: list[str] = []
    raw, seen = extract(client, "some-model", pdf(), warnings.append)  # type: ignore[arg-type]
    return raw, seen, warnings


def image_count(request: dict[str, Any]) -> int:
    return sum(part["type"] == "image_url" for part in request["messages"][1]["content"])


def test_the_first_request_has_images_and_a_strict_schema() -> None:
    client = FakeClient(GOOD)
    raw, seen, warnings = run(client)
    assert raw.amount.value == -1250 and seen.has_images and not warnings
    assert client.requests[0]["response_format"]["json_schema"]["strict"] is True
    assert image_count(client.requests[0]) == 1


def test_steps_down_when_the_endpoint_rejects_the_request() -> None:
    client = FakeClient(400, 400, f"```json\n{GOOD}\n```")
    _, seen, warnings = run(client)
    assert "response_format" not in client.requests[1] and image_count(client.requests[1]) == 1
    assert image_count(client.requests[2]) == 0
    assert not seen.has_images and len(warnings) == 1


@pytest.mark.parametrize(("code", "hint"), [(401, "LLM_API_KEY"), (404, "LLM_MODEL")])
def test_other_errors_stop_at_once_and_say_what_to_do(code: int, hint: str) -> None:
    client = FakeClient(code)
    with pytest.raises(LLMError, match=hint):
        run(client)
    assert len(client.requests) == 1


def test_a_cut_off_reply_is_repaired_once_with_more_room() -> None:
    client = FakeClient((GOOD[:200], "length"), GOOD)
    run(client)
    assert client.requests[1]["max_completion_tokens"] > 0
    with pytest.raises(LLMError, match="invalid twice"):
        run(FakeClient("{}", "{}"))


@pytest.mark.parametrize(
    ("field", "bad"),
    [("date", {"value": "Oct-ish"}), ("amount", {"figure": "-5"}),
     ("schedule_impact_days", {"figure": "1.5"})],
)  # fmt: skip
def test_unusable_values_are_sent_back_for_repair(field: str, bad: dict[str, str]) -> None:
    reply = clean_reply()
    reply[field] = {**reply[field], **bad}
    client = FakeClient(json.dumps(reply), GOOD)
    run(client)
    assert field in client.requests[1]["messages"][-1]["content"]
