"""Text to speech with ElevenLabs. See docs/architecture/voice.md."""

from collections.abc import AsyncIterator

import httpx
from pydantic import BaseModel, Field, SecretStr

from poltergeist_sdk import Plugin, TextToSpeech, secret

API = "https://api.elevenlabs.io/v1/text-to-speech"
SAMPLE_RATE = 24_000
"""PCM at 44.1 kHz needs the Pro plan."""


class ElevenLabsConfig(BaseModel):
    api_key: SecretStr = secret("ELEVENLABS_API_KEY")
    voice: str = Field(
        default="JBFqnCBsd6RMkjVDRZzb", description="Voice ID for languages without their own"
    )
    voices: dict[str, str] = Field(
        default={}, description='Voice ID per language, such as ru = "…"'
    )
    model: str = Field(default="eleven_flash_v2_5", description="ElevenLabs model ID")


plugin = Plugin("elevenlabs", config=ElevenLabsConfig)


@plugin.provider
def text_to_speech(config: ElevenLabsConfig) -> TextToSpeech:
    return ElevenLabs(config)


class ElevenLabs:
    sample_rate = SAMPLE_RATE

    def __init__(self, config: ElevenLabsConfig, http: httpx.AsyncClient | None = None) -> None:
        self._config = config
        # One connection for every reply: a new one costs 0.1-0.6 s, and it outlives 90 s idle.
        self._http = http or httpx.AsyncClient(
            timeout=10, limits=httpx.Limits(keepalive_expiry=600)
        )

    async def synthesize(self, text: str, language: str) -> AsyncIterator[bytes]:
        voice = self._config.voices.get(language, self._config.voice)
        async with self._http.stream(
            "POST",
            f"{API}/{voice}/stream",
            params={"output_format": f"pcm_{SAMPLE_RATE}"},
            headers={"xi-api-key": self._config.api_key.get_secret_value()},
            json={"text": text, "model_id": self._config.model, "language_code": language},
        ) as response:
            if response.is_error:
                await response.aread()
                raise ElevenLabsError(
                    f"ElevenLabs refused speech: {response.status_code} {response.text}"
                )
            async for chunk in response.aiter_bytes():
                yield chunk


class ElevenLabsError(Exception):
    pass
