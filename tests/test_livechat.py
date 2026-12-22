"""The voice assistant's host side: the Gemini token and setup, the settings, the voice records and the routes."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest
import yaml
from pydantic import ValidationError

from pyxis_harness import Harness, Profile
from pyxis_harness_livechat import (
    Config,
    GeminiError,
    create_token,
    instructions,
    parse_entry,
    setup_message,
    socket_url,
)

HTTP_OFF = {"id": "http", "config": {"serve": False}}
ORIGIN = "http://127.0.0.1:8765"
KEY = "test-gemini-key"
ROOT = "https://generativelanguage.googleapis.com"


def client(h, **headers):
    transport = httpx.ASGITransport(app=h.get("http").app)
    return httpx.AsyncClient(transport=transport, base_url=ORIGIN, timeout=30, headers=headers)


class Gemini:
    """A stand-in for the token endpoint: what it was asked, and its answer."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answer = httpx.Response(200, json={"name": "auth_tokens/abc123"})
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("connection refused")
        return self.answer


async def test_a_token_is_single_use_and_short_lived():
    gemini = Gemini()
    now = datetime(2026, 12, 22, 8, 0, 0, tzinfo=UTC).timestamp()
    async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as c:
        token, expires_at = await create_token(c, ROOT, KEY, now)
        assert (token, expires_at) == ("auth_tokens/abc123", int((now + 1800) * 1000))
        (request,) = gemini.requests
        assert str(request.url) == f"{ROOT}/v1beta/auth_tokens" and request.headers["x-goog-api-key"] == KEY
        body = json.loads(request.content)
        assert body["uses"] == 1 and set(body) == {"uses", "expireTime", "newSessionExpireTime"}
        opens = datetime.fromisoformat(body["newSessionExpireTime"]).timestamp()
        carries = datetime.fromisoformat(body["expireTime"]).timestamp()
        assert (round(opens - now), round(carries - now)) == (120, 1800)

        gemini.answer = httpx.Response(403, json={"error": {"message": "API key not valid."}})
        with pytest.raises(GeminiError, match=r"^HTTP 403: API key not valid\.$") as refused:
            await create_token(c, ROOT, KEY, now)
        assert refused.value.status == 403
        gemini.answer = httpx.Response(200, json={"token": "x"})
        with pytest.raises(GeminiError, match="carries no name"):
            await create_token(c, ROOT, KEY, now)
        gemini.down = True
        with pytest.raises(GeminiError, match=r"^could not reach generativelanguage\.googleapis\.com") as unreachable:
            await create_token(c, ROOT, KEY, now)
        assert unreachable.value.status is None


def test_the_socket_address_and_the_setup_message():
    path = "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained"
    assert (
        socket_url(ROOT, "auth_tokens/a b")
        == f"wss://generativelanguage.googleapis.com{path}?access_token=auth_tokens%2Fa+b"
    )
    assert socket_url("http://127.0.0.1:9000", "t").startswith(f"ws://127.0.0.1:9000{path}?access_token=t")

    config = Config(model="models/gemini-live-1", voice="Puck", instructions="  Call me Sam.  ")
    setup = setup_message(config, tasks=True)["setup"]
    assert setup["model"] == "models/gemini-live-1"
    assert setup["generationConfig"] == {
        "responseModalities": ["AUDIO"],
        "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Puck"}}},
    }
    assert (setup["inputAudioTranscription"], setup["outputAudioTranscription"], setup["sessionResumption"]) == (
        {},
        {},
        {},
    )
    assert setup["contextWindowCompression"] == {"slidingWindow": {}}
    declared = setup["tools"][0]["functionDeclarations"]
    assert [f["name"] for f in declared] == ["start_task", "add_to_task", "stop_task", "task_status"]
    assert declared[0]["parameters"]["required"] == ["instruction"] and "parameters" not in declared[2]
    text = setup["systemInstruction"]["parts"][0]["text"]
    assert text.endswith("\n\nCall me Sam.") and "Call start_task when the user asks" in text
    assert 'Turns that start with "[system note]"' in text and '"(tell the user)"' in text and "${" not in text

    plain = setup_message(Config(), tasks=False)["setup"]
    assert "tools" not in plain and plain["model"] == "models/gemini-4-live"
    assert "You have no tools here" in instructions(Config(), False) and "start_task" not in instructions(
        Config(), False
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("model", ""),
        ("model", "has space"),
        ("voice", "x" * 201),
        ("instructions", "x" * 8001),
        ("base_url", "ftp://x"),
        ("credentials", []),
    ],
)
def test_settings_that_do_not_hold_are_refused(field, value):
    with pytest.raises(ValidationError):
        Config(**{field: value})
    assert Config(base_url="http://127.0.0.1:9000/").base_url == "http://127.0.0.1:9000"


def test_a_record_entry_keeps_its_known_fields():
    said = {"role": "model", "text": "Done.", "time": 5, "interrupted": True, "open": True}
    assert parse_entry(said) == {"role": "model", "text": "Done.", "time": 5, "interrupted": True}
    command = {"kind": "action", "id": "a1", "action": "start", "text": "Write it.", "time": 6, "extra": 1}
    assert parse_entry(command) == {"kind": "action", "id": "a1", "action": "start", "text": "Write it.", "time": 6}
    assert parse_entry({"kind": "notice", "id": "n1", "event": "done", "text": "", "time": 7})["event"] == "done"
    assert parse_entry({"kind": "call", "event": "start", "time": 8, "restored": 3})["restored"] == 3
    assert parse_entry({"kind": "call", "event": "end", "time": 9, "restored": 0}) == {
        "kind": "call",
        "event": "end",
        "time": 9,
    }
    for bad in [
        None,
        {"role": "user", "text": "", "time": 1},
        {"role": "agent", "text": "x", "time": 1},
        {"role": "user", "text": "x", "time": -1},
        {"role": "user", "text": "x", "time": True},
        {"role": "user", "text": "x" * 20001, "time": 1},
        {"kind": "action", "id": "a b", "action": "start", "text": "x", "time": 1},
        {"kind": "action", "id": "a", "action": "pause", "text": "x", "time": 1},
        {"kind": "notice", "id": "n", "event": "typing", "text": "x", "time": 1},
        {"kind": "call", "event": "ring", "time": 1},
        {"kind": "other", "id": "x", "text": "x", "time": 1},
    ]:
        assert parse_entry(bad) is None, bad


async def test_status_settings_and_a_ticket(home):
    profile = Profile.init("web", home=str(home))
    gemini = Gemini()
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        live = h.get("livechat")
        live.transport = httpx.MockTransport(gemini)
        status = (await c.get("/api/livechat/status")).json()
        assert (status["configured"], status["credentials"], status["tasks"]) == (
            False,
            ["GOOGLE_API_KEY", "GEMINI_API_KEY"],
            True,
        )
        assert status["settings"] == {
            "model": "gemini-4-live",
            "voice": "Kore",
            "instructions": "",
            "restore_memory": True,
        }
        assert status["texts"]["note_prefix"] == "[system note]" and "${text}" in status["texts"]["event_done"]
        refused = await c.post("/api/livechat/token")
        assert (refused.status_code, refused.json()["detail"]) == (
            503,
            "credential GOOGLE_API_KEY / GEMINI_API_KEY is not set",
        )
        assert gemini.requests == []

        profile.credentials.set("GEMINI_API_KEY", KEY)  # the second reference resolves
        assert (await c.get("/api/livechat/status")).json()["configured"] is True
        ticket = (await c.post("/api/livechat/token")).json()
        assert (
            ticket["url"].startswith("wss://generativelanguage.googleapis.com/ws/")
            and "access_token=auth_tokens%2Fabc123" in ticket["url"]
        )
        assert ticket["setup"]["setup"]["model"] == "models/gemini-4-live" and ticket["expires_at"] > 0
        assert gemini.requests[0].headers["x-goog-api-key"] == KEY and KEY not in json.dumps(ticket)

        saved = await c.put(
            "/api/livechat/settings", json={"voice": "Puck", "instructions": " Be brief. ", "restore_memory": False}
        )
        assert saved.json() == {
            "model": "gemini-4-live",
            "voice": "Puck",
            "instructions": "Be brief.",
            "restore_memory": False,
        }
        stored = yaml.safe_load((profile.dir / "harness.patch.yaml").read_text())
        changed = {"voice": "Puck", "instructions": "Be brief.", "restore_memory": False}
        assert {"id": "livechat", "merge": True, "config": changed} in stored
        setup = (await c.post("/api/livechat/token")).json()["setup"]["setup"]
        assert setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Puck"
        assert setup["systemInstruction"]["parts"][0]["text"].endswith("\n\nBe brief.")
        bad = await c.put("/api/livechat/settings", json={"model": "two words"})
        assert bad.status_code == 422 and bad.json()["detail"].startswith("model: ")
        assert (await c.get("/api/livechat/settings")).json()["model"] == "gemini-4-live"

        # The settings section stores a key under the first reference, and removes it again.
        assert status["credential"] == {"reference": "GOOGLE_API_KEY", "configured": False, "source": None}
        resolved = (await c.get("/api/livechat/status")).json()["credential"]
        assert resolved == {"reference": "GEMINI_API_KEY", "configured": True, "source": "store"}
        typed = await c.put("/api/livechat/settings", json={"api_key": " typed-key ", "voice": "Kore"})
        assert typed.status_code == 200 and "typed-key" not in typed.text and typed.json()["voice"] == "Kore"
        assert profile.credentials.get("GOOGLE_API_KEY") == "typed-key"
        seen = (await c.get("/api/livechat/status")).json()
        assert seen["credential"] == {"reference": "GOOGLE_API_KEY", "configured": True, "source": "store"}
        assert "typed-key" not in json.dumps(seen)
        await c.post("/api/livechat/token")
        assert gemini.requests[-1].headers["x-goog-api-key"] == "typed-key"
        spaced = await c.put("/api/livechat/settings", json={"api_key": "two words", "voice": "Puck"})
        assert spaced.status_code == 422 and spaced.json()["detail"].startswith("api_key: ")
        assert (await c.get("/api/livechat/settings")).json()["voice"] == "Kore"  # nothing of a refused save is kept
        await c.put("/api/livechat/settings", json={"api_key": "", "voice": "Puck"})
        assert profile.credentials.get("GOOGLE_API_KEY") is None
        assert (await c.get("/api/livechat/status")).json()["credential"]["reference"] == "GEMINI_API_KEY"

        gemini.answer = httpx.Response(429, json={"error": {"message": "Quota exceeded."}})
        limited = await c.post("/api/livechat/token")
        assert (limited.status_code, limited.json()["detail"]) == (502, "HTTP 429: Quota exceeded.")

        # The page loads the voice plugin's audio module beside the assistant's own.
        boot = (await c.get("/plugins/boot.json")).json()
        modules = next(p for p in boot["plugins"] if p["id"] == "livechat")["modules"]
        assert sorted(modules) == ["audio.js", "call.js", "controller.js", "notes.js", "work.js"]
        assert "export class MicCapture" in (await c.get(modules["audio.js"])).text

    async with Harness(profile, patch=[HTTP_OFF], generation=2) as h2, client(h2) as c2:
        assert (await c2.get("/api/livechat/settings")).json()["voice"] == "Puck"


async def test_a_session_s_voice_record(home):
    profile = Profile.init("web", home=str(home))
    async with Harness(profile, patch=[HTTP_OFF]) as h, client(h) as c:
        session = (await c.post("/api/sessions", json={})).json()["id"]
        entries = [
            {"kind": "call", "event": "start", "time": 1},
            {"role": "user", "text": "帮我写个脚本", "time": 2},
            {"kind": "action", "id": "a1", "action": "start", "text": "写一个脚本", "time": 3},
            {"role": "model", "text": "已经开始了。", "time": 4},
        ]
        assert (await c.get(f"/api/livechat/transcript?session={session}")).json() == {"entries": []}
        assert (await c.post("/api/livechat/transcript", json={"session": session, "entries": entries})).json() == {
            "written": 4
        }
        more = [{"kind": "notice", "id": "n1", "event": "done", "text": "脚本在 a.py。", "time": 5}]
        await c.post("/api/livechat/transcript", json={"session": session, "entries": more})
        assert (await c.get(f"/api/livechat/transcript?session={session}")).json()["entries"] == entries + more
        file = h.get("livechat").transcripts.directory / f"{session}.jsonl"
        assert len(file.read_text("utf-8").splitlines()) == 5

        for body in [
            {"session": "../x", "entries": more},
            {"session": session, "entries": []},
            {"session": session, "entries": [{"role": "user", "text": "", "time": 1}]},
            {"session": session, "entries": more * 201},
        ]:
            assert (await c.post("/api/livechat/transcript", json=body)).status_code == 422
        assert (await c.get("/api/livechat/transcript?session=a/b")).status_code == 422
        assert len(file.read_text("utf-8").splitlines()) == 5

        # Another origin is not answered; a deleted session takes its record with it.
        async with client(h, origin="http://evil.example") as other:
            assert (await other.get(f"/api/livechat/transcript?session={session}")).status_code == 403
            assert (await other.post("/api/livechat/token")).status_code == 403
        assert (await c.delete(f"/api/sessions/{session}")).status_code == 200
        assert not file.exists()
        await c.post("/api/livechat/transcript", json={"session": "s2", "entries": more})
        assert (await c.delete("/api/livechat/transcript?session=s2")).json() == {"ok": True}
        assert (await c.get("/api/livechat/transcript?session=s2")).json() == {"entries": []}
