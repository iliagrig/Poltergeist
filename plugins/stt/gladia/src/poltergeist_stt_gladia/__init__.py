"""Speech to text with Gladia's live API. See docs/architecture/voice.md."""

import asyncio
import json
from collections.abc import AsyncIterable, AsyncIterator, Collection
from typing import Any

import httpx
from pydantic import BaseModel, Field, SecretStr
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from poltergeist_sdk import SAMPLE_RATE, Plugin, SpeechToText, Transcript, secret

API = "https://api.gladia.io/v2/live"


class GladiaConfig(BaseModel):
    api_key: SecretStr = secret("GLADIA_API_KEY")
    model: str | None = Field(default=None, description="Gladia's live model; unset: its default")


plugin = Plugin("gladia", config=GladiaConfig)


@plugin.provider
def speech_to_text(config: GladiaConfig) -> SpeechToText:
    return Gladia(config)


class Gladia:
    """One live session per phrase: a session kept open would stream and bill silence."""

    def __init__(self, config: GladiaConfig, http: httpx.AsyncClient | None = None) -> None:
        self._config = config
        self._http = http or httpx.AsyncClient(timeout=10)
        self._closing: set[asyncio.Task[None]] = set()

    async def transcribe(self, audio: AsyncIterable[bytes], among: Collection[str]) -> Transcript:
        chunks = aiter(audio)
        first = await anext(chunks, None)
        if first is None:
            return Transcript("", None)
        # Opening takes 0.3-0.7 s; the phrase goes on meanwhile, so buffer it.
        buffered = asyncio.Queue[bytes | None]()
        buffered.put_nowait(first)
        session = None
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(_buffer(chunks, buffered))
                session = await connect(await self._open(among))
                tasks.create_task(_send(buffered, session))
                utterances = await _finals(session)
        except ExceptionGroup as group:
            raise group.exceptions[0] from None  # the cause; the rest were cancelled by it
        finally:
            if session is not None:
                self._close_later(session)
        return _transcript(utterances, among)

    async def aclose(self) -> None:
        """Waits for sessions still closing."""
        await asyncio.gather(*self._closing)

    def _close_later(self, session: ClientConnection) -> None:
        """Gladia answers a close only after its post-processing, about a second later."""
        closing = asyncio.create_task(session.close())
        self._closing.add(closing)
        closing.add_done_callback(self._closing.discard)

    async def _open(self, among: Collection[str]) -> str:
        """The session's WebSocket URL."""
        response = await self._http.post(
            API,
            headers={"x-gladia-key": self._config.api_key.get_secret_value()},
            json={
                # Naming solaria-1, the documented default, hears worse than naming none:
                # evals/stt, Russian WER 13% against 6%, with made-up endings.
                **({"model": self._config.model} if self._config.model else {}),
                "encoding": "wav/pcm",
                "sample_rate": SAMPLE_RATE,
                "bit_depth": 16,
                "channels": 1,
                "language_config": {"languages": sorted(among), "code_switching": False},
                "messages_config": {
                    "receive_speech_events": False,
                    "receive_pre_processing_events": False,
                    "receive_realtime_processing_events": False,
                    "receive_post_processing_events": False,
                    "receive_acknowledgments": False,
                    "receive_lifecycle_events": True,
                },
            },
        )
        if response.is_error:
            raise GladiaError(f"Gladia refused a session: {response.status_code} {response.text}")
        url: str = response.json()["url"]
        return url


class GladiaError(Exception):
    pass


async def _buffer(chunks: AsyncIterator[bytes], buffered: asyncio.Queue[bytes | None]) -> None:
    async for chunk in chunks:
        buffered.put_nowait(chunk)
    buffered.put_nowait(None)


async def _send(buffered: asyncio.Queue[bytes | None], session: ClientConnection) -> None:
    try:
        while (chunk := await buffered.get()) is not None:
            await session.send(chunk)
        await session.send(json.dumps({"type": "stop_recording"}))
    except ConnectionClosed:
        return  # the receiving side says why


async def _finals(session: ClientConnection) -> list[dict[str, Any]]:
    """Final utterances until Gladia has processed all the audio."""
    utterances = []
    async for raw in session:
        message = json.loads(raw)
        match message.get("type"):
            case "transcript" if message["data"]["is_final"]:
                utterances.append(message["data"]["utterance"])
            case "end_recording":
                return utterances
    raise GladiaError("Gladia ended the session before the transcript")


def _transcript(utterances: list[dict[str, Any]], among: Collection[str]) -> Transcript:
    """Pauses split a phrase into utterances; the longest tells its language."""
    texts = [text for utterance in utterances if (text := utterance["text"].strip())]
    if not texts:
        return Transcript("", None)
    longest = max(utterances, key=lambda utterance: len(utterance["text"]))
    language = longest.get("language")
    return Transcript(" ".join(texts), language if language in among else None)
