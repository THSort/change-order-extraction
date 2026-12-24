import json
from types import SimpleNamespace
from typing import Any

import httpx2 as httpx
import pytest
from conftest import FakeClient, clean_reply, pdf
from openai import APITimeoutError

from change_order.llm import LLMError, SetupError, create_client, extract

GOOD = json.dumps(clean_reply())


def run(client: FakeClient) -> tuple[Any, Any, list[str]]:
    warnings: list[str] = []
    extraction, seen = extract(client, "some-model", pdf(), warnings.append)  # type: ignore[arg-type]
    return extraction, seen, warnings


def image_count(request: dict[str, Any]) -> int:
    return sum(part["type"] == "image_url" for part in request["messages"][1]["content"])


def test_the_first_request_has_images_and_a_strict_schema() -> None:
    client = FakeClient(GOOD)
    extraction, seen, warnings = run(client)
    assert extraction.amount.value == -1250 and seen.has_images and not warnings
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


def test_a_request_that_always_fails_does_not_blame_the_images() -> None:
    warnings: list[str] = []
    with pytest.raises(LLMError, match="HTTP 400"):
        extract(FakeClient(400, 400, 400), "some-model", pdf(), warnings.append)  # type: ignore[arg-type]
    assert not warnings


def test_two_invalid_replies_stop_the_run() -> None:
    with pytest.raises(LLMError, match="invalid twice"):
        run(FakeClient("{}", "{}"))


@pytest.mark.parametrize(
    ("field", "bad"),
    [("date", {"value": "Oct-ish"}), ("amount", {"figure": "-5"}),
     ("amount", {"figure": "1e400"}), ("schedule_impact_days", {"figure": "9" * 30})],
)  # fmt: skip
def test_unusable_values_are_sent_back_for_repair(field: str, bad: dict[str, str]) -> None:
    reply = clean_reply()
    reply[field] = {**reply[field], **bad}
    client = FakeClient(json.dumps(reply), GOOD)
    run(client)
    assert field in client.requests[1]["messages"][-1]["content"]


TIMEOUT = APITimeoutError(request=httpx.Request("POST", "https://llm.example/v1/"))
NO_MESSAGE = SimpleNamespace(choices=[SimpleNamespace(message=None, finish_reason="stop")])


@pytest.mark.parametrize(
    ("reply", "hint"),
    [
        ({"html": "a web page"}, "LLM_BASE_URL"),
        (NO_MESSAGE, "LLM_BASE_URL"),
        (json.JSONDecodeError("bad", "", 0), "LLM_BASE_URL"),
        (UnicodeEncodeError("ascii", "key", 0, 1, "curly quote"), "LLM_API_KEY"),
        (TIMEOUT, "too long"),
    ],
)
def test_odd_endpoints_give_a_clear_error(reply: Any, hint: str) -> None:
    with pytest.raises(LLMError, match=hint):
        run(FakeClient(reply))


def test_setup_errors_are_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SetupError, match="LLM_API_KEY"):
        create_client()
    monkeypatch.setenv("LLM_API_KEY", "test")
    assert create_client()[1] == "claude-opus-5-6"
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example/v1")
    with pytest.raises(SetupError, match="LLM_MODEL"):
        create_client()
