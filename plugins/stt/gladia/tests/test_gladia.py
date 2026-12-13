import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable, Coroutine, Iterable
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from websockets.asyncio.server import ServerConnection, serve

from poltergeist_sdk import SpeechToText, Transcript
from poltergeist_stt_gladia import Gladia, GladiaConfig, GladiaError, plugin

CONFIG = GladiaConfig(api_key=SecretStr("gl-test"))
AMONG = {"en", "ru"}


def final(text: str, language: str) -> dict[str, Any]:
    return {
        "type": "transcript",
        "data": {"is_final": True, "utterance": {"text": text, "language": language}},
    }


def partial(text: str) -> dict[str, Any]:
    return {
        "type": "transcript",
        "data": {"is_final": False, "utterance": {"text": text, "language": "und"}},
    }


END = {"type": "end_recording"}


class FakeGladia:
    """Answers stop_recording with `replies`, then keeps the session open, as Gladia does."""

    def __init__(self, replies: Iterable[dict[str, Any]], *, opening: float = 0) -> None:
        self.replies = list(replies)
        self.opening = opening
        self.sessions: list[dict[str, Any]] = []
        self.headers: list[str] = []
        self.audio: list[bytes] = []
        self.url = ""

    async def open(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(self.opening)
        self.headers.append(request.headers["x-gladia-key"])
        self.sessions.append(json.loads(request.content))
        return httpx.Response(201, json={"id": "1", "url": self.url})

    async def session(self, connection: ServerConnection) -> None:
        async for message in connection:
            if isinstance(message, bytes):
                self.audio.append(message)
            elif json.loads(message) == {"type": "stop_recording"}:
                for reply in self.replies:
                    await connection.send(json.dumps(reply))
                await asyncio.wait_for(connection.wait_closed(), 5)


type Opener = Callable[[httpx.Request], Coroutine[None, None, httpx.Response]]


def timed(
    gladia: FakeGladia,
    recording: AsyncIterator[bytes],
    opener: Opener | None = None,
    config: GladiaConfig = CONFIG,
) -> tuple[Transcript, float]:
    """The transcript, and how long it took."""

    async def run() -> tuple[Transcript, float]:
        async with (
            serve(gladia.session, "127.0.0.1", 0) as server,
            httpx.AsyncClient(transport=httpx.MockTransport(opener or gladia.open)) as http,
        ):
            gladia.url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            gladia_stt = Gladia(config, http)
            start = time.monotonic()
            try:
                transcript = await gladia_stt.transcribe(recording, AMONG)
                return transcript, time.monotonic() - start
            finally:
                await gladia_stt.aclose()

    return asyncio.run(run())


def transcribe(
    gladia: FakeGladia, chunks: Iterable[bytes], opener: Opener | None = None
) -> Transcript:
    return timed(gladia, audio(chunks), opener)[0]


async def audio(chunks: Iterable[bytes]) -> AsyncIterator[bytes]:
    for chunk in chunks:
        yield chunk
        await asyncio.sleep(0)


def test_final_utterances_make_the_transcript() -> None:
    gladia = FakeGladia([partial("кото"), final("Который час?", "ru"), final(" Да. ", "en"), END])
    assert transcribe(gladia, [b"ab", b"cd"]) == Transcript("Который час? Да.", "ru")


def test_audio_goes_as_recorded_then_the_phrase_ends() -> None:
    gladia = FakeGladia([END], opening=0.2)
    transcribe(gladia, [b"a", b"b", b"c"])
    assert gladia.audio == [b"a", b"b", b"c"], "buffered while the session opened"
    assert gladia.headers == ["gl-test"]
    [session] = gladia.sessions
    assert session["sample_rate"] == 16_000
    assert session["language_config"] == {"languages": ["en", "ru"], "code_switching": False}
    assert "model" not in session, "Gladia's default hears better than solaria-1 named"


def test_a_model_set_in_the_config_is_asked_for() -> None:
    gladia = FakeGladia([END])
    config = CONFIG.model_copy(update={"model": "solaria-1"})
    timed(gladia, audio([b"a"]), config=config)
    [session] = gladia.sessions
    assert session["model"] == "solaria-1"


def test_the_transcript_doesnt_wait_for_the_session_to_close() -> None:
    _, took = timed(FakeGladia([final("hi", "en"), END]), audio([b"a"]))
    assert took < 1, "the fake keeps the session open until the client closes it"


@pytest.mark.parametrize(
    ("replies", "transcript"),
    [
        ([END], Transcript("", None)),
        ([final("hallo", "de"), END], Transcript("hallo", None)),
    ],
    ids=["silence", "another language"],
)
def test_what_isnt_a_phrase_in_a_known_language(
    replies: list[dict[str, Any]], transcript: Transcript
) -> None:
    assert transcribe(FakeGladia(replies), [b"a"]) == transcript


def test_no_audio_opens_no_session() -> None:
    gladia = FakeGladia([END])
    assert transcribe(gladia, []) == Transcript("", None)
    assert gladia.sessions == []


def test_a_refused_session_says_why() -> None:
    async def refuse(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "invalid key"})

    with pytest.raises(GladiaError, match="401"):
        transcribe(FakeGladia([END]), [b"a"], refuse)


def test_a_session_that_ends_early_is_an_error() -> None:
    class Hangs(FakeGladia):
        async def session(self, connection: ServerConnection) -> None:
            await connection.close()

    with pytest.raises(GladiaError, match="before the transcript"):
        transcribe(Hangs([]), [b"a"])


def test_a_failing_recording_fails_the_transcript_with_its_own_error() -> None:
    async def broken() -> AsyncIterator[bytes]:
        yield b"a"
        await asyncio.sleep(0.2)  # mid-phrase, with the session open
        raise OSError("mic unplugged")

    with pytest.raises(OSError, match="mic unplugged"):
        timed(FakeGladia([END]), broken())


def test_the_plugin_provides_speech_to_text() -> None:
    assert isinstance(plugin.providers[SpeechToText].create(CONFIG), Gladia)
