import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from poltergeist_sdk import TextToSpeech
from poltergeist_tts_elevenlabs import ElevenLabs, ElevenLabsConfig, ElevenLabsError, plugin

CONFIG = ElevenLabsConfig(api_key=SecretStr("el-test"), voices={"ru": "anna"})


class FakeElevenLabs:
    def __init__(self, status: int = 200, audio: bytes = b"\x01\x00\x02\x00") -> None:
        self.status = status
        self.audio = audio
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": {"message": "quota exceeded"}})
        return httpx.Response(200, content=self.audio)


def synthesize(fake: FakeElevenLabs, text: str, language: str) -> bytes:
    async def run() -> bytes:
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)) as http:
            speech = ElevenLabs(CONFIG, http)
            return b"".join([chunk async for chunk in speech.synthesize(text, language)])

    return asyncio.run(run())


def test_speech_comes_as_pcm_in_the_replys_language() -> None:
    fake = FakeElevenLabs()
    assert synthesize(fake, "Готово.", "ru") == fake.audio
    [request] = fake.requests
    assert request.url.path == "/v1/text-to-speech/anna/stream"
    assert request.url.params["output_format"] == "pcm_24000"
    assert request.headers["xi-api-key"] == "el-test"
    assert json.loads(request.content) == {
        "text": "Готово.",
        "model_id": "eleven_flash_v2_5",
        "language_code": "ru",
    }


def test_a_language_without_its_own_voice_gets_the_default() -> None:
    fake = FakeElevenLabs()
    synthesize(fake, "Done.", "en")
    assert fake.requests[0].url.path == "/v1/text-to-speech/JBFqnCBsd6RMkjVDRZzb/stream"


def test_a_refusal_says_why() -> None:
    with pytest.raises(ElevenLabsError, match=r"429.*quota exceeded"):
        synthesize(FakeElevenLabs(status=429), "Done.", "en")


def test_the_plugin_provides_text_to_speech_at_24_khz() -> None:
    speech = plugin.providers[TextToSpeech].create(CONFIG)
    assert isinstance(speech, ElevenLabs)
    assert speech.sample_rate == 24_000
