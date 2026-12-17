import asyncio
import json
from collections.abc import Sequence
from typing import Any

import httpx2
import pytest
from anthropic import APIStatusError, AsyncAnthropic, DefaultAsyncHttpxClient
from pydantic import JsonValue, SecretStr

from felix_llm_anthropic import MAX_TOKENS, AnthropicConfig, Claude, StepError, plugin
from felix_sdk import LanguageModel, Message, Replay, Tool, ToolCall, ToolResult

SYSTEM = "You are Felix."
NOW = Tool("clock-now", "Tell the current time.", {"type": "object", "properties": {}})
THINKING: dict[str, JsonValue] = {"type": "thinking", "thinking": "", "signature": "sig-1"}
CALL: dict[str, JsonValue] = {"type": "tool_use", "id": "toolu_1", "name": "clock-now", "input": {}}

type Block = dict[str, Any]


class Api:
    """Anthropic's Messages API, streaming each reply's blocks as its SSE events."""

    def __init__(self, *replies: tuple[Sequence[Block], str], status: int = 200) -> None:
        self.replies = list(replies)
        self.status = status
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "overloaded"}}
            return httpx2.Response(self.status, json=error)
        blocks, stop = self.replies.pop(0)
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content="".join(_sse(event) for event in _events(blocks, stop)).encode(),
        )

    def client(self) -> AsyncAnthropic:
        transport = httpx2.MockTransport(self)
        return AsyncAnthropic(
            api_key="test",
            base_url="https://api.test",
            max_retries=0,
            http_client=DefaultAsyncHttpxClient(transport=transport),
        )


def _events(blocks: Sequence[Block], stop: str) -> list[dict[str, Any]]:
    usage = {"input_tokens": 3, "output_tokens": 1}
    message: dict[str, Any] = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": usage,
    }
    events: list[dict[str, Any]] = [{"type": "message_start", "message": message}]
    for index, block in enumerate(blocks):
        match block:
            case {"type": "text", "text": str(text)}:
                start: Block = {"type": "text", "text": ""}
                deltas = [{"type": "text_delta", "text": piece} for piece in text.split("|")]
            case {"type": "tool_use", "input": arguments}:
                start = {**block, "input": {}}
                deltas = [{"type": "input_json_delta", "partial_json": json.dumps(arguments)}]
            case {"type": "thinking", "signature": str(signature)}:
                start = {"type": "thinking", "thinking": "", "signature": ""}
                deltas = [{"type": "signature_delta", "signature": signature}]
        events.append({"type": "content_block_start", "index": index, "content_block": start})
        events += [{"type": "content_block_delta", "index": index, "delta": d} for d in deltas]
        events.append({"type": "content_block_stop", "index": index})
    stopped = {"stop_reason": stop, "stop_sequence": None}
    events.append({"type": "message_delta", "delta": stopped, "usage": {"output_tokens": 9}})
    events.append({"type": "message_stop"})
    return events


def _sse(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


def text(said: str) -> Block:
    """`|` splits it into the deltas it streams in."""
    return {"type": "text", "text": said}


def claude(api: Api, effort: str = "low") -> Claude:
    config = AnthropicConfig.model_validate({"api_key": SecretStr("test"), "effort": effort})
    return Claude(config, api.client())


def step(
    model: Claude, messages: Sequence[Message], tools: Sequence[Tool] = (NOW,)
) -> list[str | ToolCall | Replay]:
    async def collect() -> list[str | ToolCall | Replay]:
        return [item async for item in model.respond(SYSTEM, messages, tools)]

    return asyncio.run(collect())


ASKED = Message("user", text="Phrase: кто написал «Войну и мир»")


def test_text_comes_as_claude_writes_it() -> None:
    api = Api(([text("Лев |Толстой.")], "end_turn"))
    assert step(claude(api), [ASKED]) == ["Лев ", "Толстой."]


def test_the_request_caches_the_system_prompt_and_tools_and_thinks_adaptively() -> None:
    api = Api(([text("Ок.")], "end_turn"))
    step(claude(api, effort="medium"), [ASKED])
    [request] = api.requests
    assert request["model"] == "claude-haiku-5-5"
    assert request["max_tokens"] == MAX_TOKENS
    assert request["system"] == [
        {"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}
    ]
    assert request["tools"] == [
        {
            "name": "clock-now",
            "description": "Tell the current time.",
            "input_schema": {"type": "object", "properties": {}},
            "eager_input_streaming": True,
        }
    ]
    assert request["thinking"] == {"type": "adaptive"}
    assert request["output_config"] == {"effort": "medium"}
    assert request["messages"] == [{"role": "user", "content": ASKED.text}]
    assert request["stream"] is True


def test_calls_come_after_the_text_with_the_step_to_send_back() -> None:
    zone: dict[str, JsonValue] = {**CALL, "id": "toolu_2", "input": {"zone": "Asia/Tokyo"}}
    api = Api(([THINKING, text("Смотрю."), CALL, zone], "tool_use"))
    assert step(claude(api), [ASKED]) == [
        "Смотрю.",
        ToolCall("toolu_1", "clock-now", {}),
        ToolCall("toolu_2", "clock-now", {"zone": "Asia/Tokyo"}),
        Replay([THINKING, {"type": "text", "text": "Смотрю."}, CALL, zone]),
    ]


def test_the_step_goes_back_as_claude_wrote_it_with_the_results() -> None:
    api = Api(([text("Сейчас 14:05.")], "end_turn"))
    results = [
        ToolResult("toolu_1", {"kind": "current_time", "time": "Thursday 2026-12-17 14:05"}),
        ToolResult("toolu_2", "done"),
        ToolResult("toolu_3", {"error": "no_alarm"}, failed=True),
    ]
    step(
        claude(api),
        [
            ASKED,
            Message(
                "assistant",
                calls=[ToolCall("toolu_1", "clock-now", {})],
                replay=Replay([THINKING, CALL]),
            ),
            Message("user", results=results),
        ],
    )
    assert api.requests[0]["messages"][1:] == [
        {"role": "assistant", "content": [THINKING, CALL]},
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_1",
                    "content": '{"kind": "current_time", "time": "Thursday 2026-12-17 14:05"}',
                    "is_error": False,
                },
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_2",
                    "content": "done",
                    "is_error": False,
                },
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_3",
                    "content": '{"error": "no_alarm"}',
                    "is_error": True,
                },
            ],
        },
    ]


def test_a_step_without_a_replay_goes_back_as_its_text_and_calls() -> None:
    api = Api(([text("Ок.")], "end_turn"))
    call = ToolCall("toolu_1", "clock-now", {})
    step(claude(api), [ASKED, Message("assistant", text="Смотрю.", calls=[call])])
    assert api.requests[0]["messages"][1] == {
        "role": "assistant",
        "content": [{"type": "text", "text": "Смотрю."}, CALL],
    }


@pytest.mark.parametrize(
    ("stop", "error"), [("max_tokens", f"past {MAX_TOKENS} tokens"), ("refusal", "refused")]
)
def test_a_step_cut_short_raises_after_the_text_so_far(stop: str, error: str) -> None:
    api = Api(([text("Лев |Тол")], stop))
    said: list[str | ToolCall | Replay] = []

    async def collect() -> None:
        async for item in claude(api).respond(SYSTEM, [ASKED], [NOW]):
            said.append(item)  # noqa: PERF401 - what came before the error counts

    with pytest.raises(StepError, match=error):
        asyncio.run(collect())
    assert said == ["Лев ", "Тол"]


def test_an_api_error_raises() -> None:
    with pytest.raises(APIStatusError, match="overloaded"):
        step(claude(Api(status=529)), [ASKED])


def test_the_plugin_provides_a_language_model() -> None:
    assert LanguageModel in plugin.providers
    assert AnthropicConfig.model_fields["api_key"].json_schema_extra == {"env": "ANTHROPIC_API_KEY"}
