"""Voice mode's host side: the speech service client, the settings, the routes and who may call them."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
import yaml
from pydantic import ValidationError

from pyxis_harness import Harness, Profile
from pyxis_harness_voice import Config, parse_models, sample_rate_of
from pyxis_harness_voice.service import SAMPLE_RATE_HEADER

HTTP_OFF = {"id": "http", "config": {"serve": False}}
ORIGIN = "http://127.0.0.1:8765"
KEY = "sk-or-test-voice"
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(24) + b"data" + bytes(8)
PCM = bytes(range(64))
LISTED = {
    "transcription": [{"id": "z/asr", "name": "Z"}, {"id": "a/asr"}, {"name": "no id"}, "junk"],
    "speech": [{"id": "s/tts", "name": "S", "supported_voices": ["v2", "", 3, "v1"]}, {"id": "b/tts"}],
}


def client(h, **headers):
    transport = httpx.ASGITransport(app=h.get("http").app)
    return httpx.AsyncClient(transport=transport, base_url=ORIGIN, timeout=30, headers=headers)


class SpeechService:
    """A stand-in for the speech service: what it was asked, and the answers it gives."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.refuse: tuple[int, str] | None = None
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("connection refused")
        if self.refuse is not None:
            return httpx.Response(self.refuse[0], text=self.refuse[1])
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": LISTED[request.url.params["output_modalities"]]})
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": "  帮我看看目录 \n"})
        return httpx.Response(200, content=PCM, headers={"content-type": "audio/pcm;rate=16000;channels=1"})

    def bodies(self, suffix: str) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if r.url.path.endswith(suffix)]


@pytest.fixture
def speech() -> SpeechService:
    return SpeechService()


def test_the_rate_of_a_pcm_stream_and_the_model_lists():
    assert sample_rate_of("audio/pcm;rate=16000;channels=1") == 16000
    assert [sample_rate_of(v) for v in (None, "audio/pcm", "audio/pcm;rate=12", "audio/pcm;rate=999999")] == [24000] * 4
    assert parse_models(LISTED["transcription"], LISTED["speech"]) == {
        "transcription": [{"id": "a/asr", "name": "a/asr"}, {"id": "z/asr", "name": "Z"}],
        "speech": [
            {"id": "b/tts", "name": "b/tts", "voices": []},
            {"id": "s/tts", "name": "S", "voices": ["v2", "v1"]},
        ],
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("voice", "two words"),
        ("speech_model", ""),
        ("language", "zho"),
        ("end_silence_ms", 299),
        ("end_silence_ms", 2001),
    ],
)
def test_settings_that_do_not_hold_are_refused(field, value):
    with pytest.raises(ValidationError):
        Config(**{field: value})
    assert Config(base_url="https://x.test/v1/").base_url == "https://x.test/v1"


async def test_status_settings_and_models(home, speech):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        voice = h.get("voice")
        voice.transport = httpx.MockTransport(speech)
        status = (await c.get("/api/voice/status")).json()
        assert status["configured"] is False and status["credential"]["reference"] == "OPENROUTER_API_KEY"
        assert status["settings"] == {
            "transcription_model": "qwen/qwen3-asr-1.7b",
            "speech_model": "bytedance-seed/seed-tts-3-0",
            "voice": "multi_female_wenrouzhishijieshuonv_v3_uranus_bigtts",
            "language": "",
            "end_silence_ms": 700,
        }
        # Without the key nothing is sent to the speech service.
        for path, sent in (("/transcribe", {"content": WAV}), ("/speak", {"json": {"text": "你好"}})):
            refused = await c.post(f"/api/voice{path}", **sent)
            assert refused.status_code == 503 and refused.json()["detail"] == "credential OPENROUTER_API_KEY is not set"
        assert speech.requests == []
        profile.credentials.set("OPENROUTER_API_KEY", KEY)
        assert (await c.get("/api/voice/status")).json()["credential"] == {
            "reference": "OPENROUTER_API_KEY",
            "configured": True,
            "source": "store",
        }
        # A field left out keeps its value; one that does not hold names itself and changes nothing.
        saved = await c.put("/api/voice/settings", json={"language": "zh", "end_silence_ms": 1000})
        assert saved.json() == {**status["settings"], "language": "zh", "end_silence_ms": 1000}
        bad = await c.put("/api/voice/settings", json={"voice": "has space", "language": "en"})
        assert bad.status_code == 422 and bad.json()["detail"].startswith("voice: ")
        assert (await c.get("/api/voice/settings")).json()["language"] == "zh"
        # The model list is fetched once and then served from memory.
        models = (await c.get("/api/voice/models")).json()
        assert [m["id"] for m in models["speech"]] == ["b/tts", "s/tts"] and models["speech"][1]["voices"] == [
            "v2",
            "v1",
        ]
        assert (await c.get("/api/voice/models")).json() == models
        assert [r.url.params["output_modalities"] for r in speech.requests] == ["transcription", "speech"]
        assert all("authorization" not in r.headers for r in speech.requests)
        # The page gets its script and the two modules it imports.
        described = next(c for c in h.get("webui").clients() if c["entry"] == "voice")
        assert described["modules"] == ["audio.js", "mode.js"]
    # The settings are in the profile patch: the next generation starts with them.
    patch = yaml.safe_load(profile.patch_path.read_text())
    assert next(op for op in patch if op["id"] == "voice")["config"] == {"language": "zh", "end_silence_ms": 1000}
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        assert (await c.get("/api/voice/settings")).json()["end_silence_ms"] == 1000


async def test_a_recording_becomes_text_and_a_sentence_becomes_speech(home, speech):
    profile = Profile.init("web", home=str(home))
    profile.credentials.set("OPENROUTER_API_KEY", KEY)
    patch = [
        HTTP_OFF,
        {"id": "voice", "merge": True, "config": {"language": "zh", "base_url": "https://speech.test/v1/"}},
    ]
    async with Harness(profile, patch=patch) as h, client(h) as c:
        h.get("voice").transport = httpx.MockTransport(speech)
        heard = await c.post("/api/voice/transcribe", content=WAV, headers={"content-type": "audio/wav"})
        assert heard.json() == {"text": "帮我看看目录"}
        asked = speech.requests[-1]
        assert str(asked.url) == "https://speech.test/v1/audio/transcriptions"
        assert asked.headers["authorization"] == f"Bearer {KEY}"
        body = speech.bodies("/audio/transcriptions")[0]
        assert body == {
            "model": "qwen/qwen3-asr-1.7b",
            "input_audio": {"data": base64.b64encode(WAV).decode(), "format": "wav"},
            "language": "zh",
        }
        assert (await c.post("/api/voice/transcribe", content=b"")).status_code == 400
        assert (await c.post("/api/voice/transcribe", content=bytes(4 * 1024 * 1024 + 1))).status_code == 413
        # A sentence: the PCM as the service sends it, and its rate in a header.
        spoken = await c.post("/api/voice/speak", json={"text": "好的。"})
        assert spoken.content == PCM and spoken.headers[SAMPLE_RATE_HEADER] == "16000"
        assert spoken.headers["content-type"] == "application/octet-stream"
        assert speech.bodies("/audio/speech")[-1] == {
            "model": "bytedance-seed/seed-tts-3-0",
            "input": "好的。",
            "voice": "multi_female_wenrouzhishijieshuonv_v3_uranus_bigtts",
            "response_format": "pcm",
        }
        # A preview speaks with another model and voice; the settings stay.
        await c.post("/api/voice/speak", json={"text": "试听", "speech_model": "s/tts", "voice": "v1"})
        assert [speech.bodies("/audio/speech")[-1][k] for k in ("model", "voice")] == ["s/tts", "v1"]
        assert (await c.get("/api/voice/settings")).json()["speech_model"] == "bytedance-seed/seed-tts-3-0"
        for text in ("", "   ", "字" * 2001):
            assert (await c.post("/api/voice/speak", json={"text": text})).status_code == 400
        assert (await c.post("/api/voice/speak", json={"text": "好", "voice": "two words"})).status_code == 422
        # What the service refuses, and a service that is not there, are told apart from the caller's mistakes.
        speech.refuse = (429, json.dumps({"error": {"message": "rate limited"}}))
        for path, sent in (("/transcribe", {"content": WAV}), ("/speak", {"json": {"text": "你好"}})):
            refused = await c.post(f"/api/voice{path}", **sent)
            assert (refused.status_code, refused.json()["detail"]) == (502, "HTTP 429: rate limited")
        speech.refuse, speech.down = None, True
        gone = await c.post("/api/voice/transcribe", content=WAV)
        assert gone.status_code == 502 and gone.json()["detail"].startswith("could not reach speech.test")


async def test_the_routes_answer_the_harness_s_own_page_only(home, speech):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h:
        allowed = [
            {},
            {"origin": ORIGIN},
            {"sec-fetch-site": "same-origin"},
            {"host": "localhost:8765"},
            {"host": "[::1]:8765"},
        ]
        refused = [
            {"host": "evil.example"},
            {"host": "127.0.0.1.evil.example"},
            {"origin": "http://evil.example"},
            {"origin": "http://127.0.0.1:9999"},
            {"sec-fetch-site": "cross-site"},
        ]
        for headers, status in [*((a, 200) for a in allowed), *((r, 403) for r in refused)]:
            async with client(h, **headers) as c:
                assert (await c.get("/api/voice/status")).status_code == status, headers
        # A request from another machine is refused whatever it says about itself.
        transport = httpx.ASGITransport(app=h.get("http").app, client=("192.168.1.20", 50000))
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as c:
            assert (await c.get("/api/voice/status")).status_code == 403
