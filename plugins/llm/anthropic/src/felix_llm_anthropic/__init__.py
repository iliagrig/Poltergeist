"""Claude for the agent, through Anthropic's API. See docs/architecture/agent.md."""

import json
from collections.abc import AsyncIterator, Sequence
from typing import Final, Literal, cast

from anthropic import AsyncAnthropic
from anthropic.types import (
    ContentBlockParam,
    MessageParam,
    ToolParam,
    ToolResultBlockParam,
    ToolUseBlockParam,
)
from pydantic import BaseModel, Field, JsonValue, SecretStr

from felix_sdk import LanguageModel, Message, Plugin, Replay, Tool, ToolCall, secret

MAX_TOKENS: Final = 1000
"""A step's output, thinking included: docs/architecture/agent.md#limits."""
TIMEOUT: Final = 10.0
"""Seconds: the agent's whole turn gets no more."""


class AnthropicConfig(BaseModel):
    api_key: SecretStr = secret("ANTHROPIC_API_KEY")
    model: str = Field(default="claude-haiku-5-5", description="Claude's model ID")
    effort: Literal["low", "medium", "high"] = Field(
        default="low", description="How much Claude thinks before it answers: more is slower"
    )


plugin = Plugin("anthropic", config=AnthropicConfig)


@plugin.provider
def language_model(config: AnthropicConfig) -> LanguageModel:
    return Claude(config)


class StepError(Exception):
    """Claude stopped before the step's end: it ran out of tokens, or refused."""


class Claude:
    """Adaptive thinking, the system prompt and tools cached, tool input streamed as written."""

    def __init__(self, config: AnthropicConfig, client: AsyncAnthropic | None = None) -> None:
        self._config = config
        self._client = client or AsyncAnthropic(
            api_key=config.api_key.get_secret_value(), timeout=TIMEOUT
        )

    async def respond(
        self, system: str, messages: Sequence[Message], tools: Sequence[Tool]
    ) -> AsyncIterator[str | ToolCall | Replay]:
        async with self._client.messages.stream(
            model=self._config.model,
            max_tokens=MAX_TOKENS,
            # Tools come before the system prompt, so this caches both.
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            tools=[_tool(tool) for tool in tools],
            messages=[_message(message) for message in messages],
            thinking={"type": "adaptive"},
            output_config={"effort": self._config.effort},
        ) as stream:
            async for event in stream:
                if event.type == "text":
                    yield event.text
            reply = await stream.get_final_message()
        if reply.stop_reason == "max_tokens":
            raise StepError(f"the step ran past {MAX_TOKENS} tokens")
        if reply.stop_reason == "refusal":
            category = reply.stop_details.category if reply.stop_details else None
            raise StepError(f"Claude refused: {category}")
        calls = [
            ToolCall(block.id, block.name, cast(JsonValue, block.input))
            for block in reply.content
            if block.type == "tool_use"
        ]
        for call in calls:
            yield call
        if calls:
            # Its thinking must come back with the results, signed and unchanged.
            yield Replay(
                [block.model_dump(mode="json", exclude_none=True) for block in reply.content]
            )


def _tool(tool: Tool) -> ToolParam:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": cast(dict[str, object], tool.parameters),
        # The agent validates the input: the command's model does.
        "eager_input_streaming": True,
    }


def _message(message: Message) -> MessageParam:
    if message.role == "assistant":
        return {"role": "assistant", "content": _said(message)}
    if message.results:
        results: list[ToolResultBlockParam] = [
            {
                "type": "tool_result",
                "tool_use_id": result.call,
                "content": (
                    result.content
                    if isinstance(result.content, str)
                    else json.dumps(result.content, ensure_ascii=False)
                ),
                "is_error": result.failed,
            }
            for result in message.results
        ]
        return {"role": "user", "content": results}
    return {"role": "user", "content": message.text}


def _said(message: Message) -> list[ContentBlockParam]:
    if message.replay is not None:
        return cast(list[ContentBlockParam], message.replay.content)
    said: list[ContentBlockParam] = [{"type": "text", "text": message.text}] if message.text else []
    for call in message.calls:
        used: ToolUseBlockParam = {
            "type": "tool_use",
            "id": call.id,
            "name": call.name,
            "input": cast(dict[str, object], call.args),
        }
        said.append(used)
    return said
