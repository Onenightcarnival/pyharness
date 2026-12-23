"""Sessions and runs over the Agent Client Protocol: the harness's graphs behind ``deepagents-acp``."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

from pyxis_harness import Harness, Profile
from pyxis_harness_agent_acp import Transcript, events_of
from pyxis_harness_deepagents_acp import pipe
from testkit import scripted, tools as testtools


def patch(replies, by_generation=None):
    # The agent reports a tool call from the model's streamed chunks.
    model = {"replies": replies, "stream": True, **({"by_generation": by_generation} if by_generation else {})}
    return [
        {"id": "scripted", "name": "testkit.scripted", "after": "llm", "config": model},
        {"id": "llm", "config": {"default": "scripted:test"}},
        {"id": "testtools", "name": "testkit.tools", "after": "tools"},
        {"id": "http", "config": {"serve": False}},
        # The agent behind the protocol, and the run service that is its client.
        {"id": "deepagents-acp", "name": "pyxis-harness-deepagents-acp", "after": "agent-loop"},
        {"id": "agents", "name": "pyxis-harness-agent-acp"},
    ]


def client(h):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=h.get("http").app), base_url="http://t", timeout=60)


def called(name: str, call_id: str, **args):
    return {"content": "", "tool_calls": [{"name": name, "args": args, "id": call_id}]}


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def profile(home):
    return Profile.init("web", home=str(home))


async def test_the_link_carries_messages_both_ways_until_it_is_closed():
    here, there = pipe()
    await here.send({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"text": "你好"}})
    await there.send({"jsonrpc": "2.0", "id": 1, "result": {}})
    assert (await there.receive())["params"] == {"text": "你好"} and (await here.receive())["result"] == {}
    await here.close()
    assert await there.receive() is None and await there.receive() is None and await here.receive() is None
    with pytest.raises(ConnectionError):
        await here.send({})


def test_a_transcript_is_built_from_what_was_sent_and_the_run_events():
    transcript = Transcript()
    transcript.human("写个脚本", ["data:image/png;base64,AAAA"])
    for event in [
        {"type": "reasoning", "text": "先看"},
        {"type": "reasoning", "text": "目录"},
        {"type": "token", "text": "我看一下。"},
        {"type": "tool_call", "id": "c1", "name": "ls", "args": {"path": "/"}},
        {"type": "context", "system": 1},
        {"type": "tool_result", "id": "c1", "name": "ls", "status": "success", "content": "a.py"},
        {"type": "token", "text": "有 "},
        {"type": "token", "text": "a.py。"},
    ]:
        transcript.observe(event)
    shown = [{k: v for k, v in m.items() if k != "id"} for m in transcript.messages]
    assert shown == [
        {
            "role": "human",
            "content": "写个脚本",
            "text": "写个脚本",
            "attachments": [],
            "images": ["data:image/png;base64,AAAA"],
        },
        {
            "role": "ai",
            "content": "我看一下。",
            "reasoning": "先看目录",
            "tool_calls": [{"id": "c1", "name": "ls", "args": {"path": "/"}}],
        },
        {"role": "tool", "content": "a.py", "tool_call_id": "c1", "name": "ls", "status": "success"},
        {"role": "ai", "content": "有 a.py。"},
    ]
    assert len({m["id"] for m in transcript.messages}) == 4
    assert events_of(object(), {}) == []


async def test_a_message_runs_through_the_protocol_and_the_session_outlasts_a_restart(profile):
    scripted.CALLS.clear()
    testtools.RESULTS.clear()
    replies = [called("shout", "c1", text="hi"), {"content": "done: HI"}]
    later = {2: [{"content": "still here"}]}
    async with Harness(profile, patch=patch(replies, later)) as h, client(h) as c:
        assert h.get("agents").name == "pyxis-harness-agent-acp" and h.get("acpAgent") is not None
        session = (await c.post("/api/sessions", json={"mode": "workspace-write"})).json()
        sid = session["id"]
        assert (session["mode"], session["preset"], session["temporary"]) == ("workspace-write", "standard", False)
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "shout hi"})).text)
        kinds = [e["type"] for e in seen if e["type"] != "context"]
        assert kinds == ["tool_call", "tool_result", "token", "done"], kinds
        call, result, token, done = (e for e in seen if e["type"] != "context")
        assert (call["name"], call["args"], call["id"]) == ("shout", {"text": "hi"}, "c1")
        assert (result["id"], result["name"], result["status"], result["content"]) == ("c1", "shout", "success", "HI")
        assert token["text"] == "done: HI" and done["outcome"] == "completed"
        # The tool ran in the harness's own pipeline, under the session's id.
        assert testtools.RESULTS == [("shout", "HI")]
        system = next(call for call in scripted.CALLS if "messages" in call)["messages"][0]
        assert system[0] == "system" and "PyxisHarness" in system[1]

        detail = (await c.get(f"/api/sessions/{sid}")).json()
        assert [m["role"] for m in detail["messages"]] == ["human", "ai", "tool", "ai"]
        assert detail["messages"][0]["text"] == "shout hi" and detail["messages"][-1]["content"] == "done: HI"
        assert detail["messages"][1]["tool_calls"] == [{"id": "c1", "name": "shout", "args": {"text": "hi"}}]
        assert (detail["title"], detail["busy"], detail["pending"], detail["failure"]) == ("shout hi", False, [], None)
        # The turn is recorded and reported as with the graph driven directly.
        (turn,) = detail["turns"]
        assert (turn["outcome"], turn["stats"]["tool_calls"], turn["kind"]) == ("completed", 1, "message")
        assert done["extras"]["turn"]["run_id"] == turn["run_id"]

        assert (await c.post("/api/sessions", json={"temporary": True})).status_code == 422
        # The session's permission mode is the agent's session mode; an agent preset is not the agent's to take.
        switched = await c.put(f"/api/sessions/{sid}/mode", json={"mode": "read-only"})
        assert (switched.status_code, switched.json()["mode"]) == (200, "read-only")
        assert (await c.put(f"/api/sessions/{sid}/mode", json={"mode": "nope"})).status_code == 422
        assert (await c.put(f"/api/sessions/{sid}/preset", json={"preset": "creator"})).status_code == 422
        await c.put(f"/api/sessions/{sid}/mode", json={"mode": "workspace-write"})
        assert (await c.post(f"/api/sessions/{sid}/retry")).status_code == 409

    # The next generation loads the session from the agent and goes on in it.
    async with Harness(profile, patch=patch([], later), generation=2) as h2, client(h2) as c2:
        assert [s["id"] for s in (await c2.get("/api/sessions")).json()] == [sid]
        assert len((await c2.get(f"/api/sessions/{sid}")).json()["messages"]) == 4
        seen = events((await c2.post(f"/api/sessions/{sid}/messages", json={"content": "again"})).text)
        assert [e["type"] for e in seen if e["type"] != "context"] == ["token", "done"]
        assert seen[-1]["outcome"] == "completed"
        # The model saw the first generation's turn: the agent kept the thread.
        sent = [text for role, text in scripted.CALLS[-1]["messages"] if role in ("human", "tool")]
        assert sent == ["shout hi", "HI", "again"]
        roles = [m["role"] for m in (await c2.get(f"/api/sessions/{sid}")).json()["messages"]]
        assert roles == ["human", "ai", "tool", "ai", "human", "ai"]
        assert (await c2.delete(f"/api/sessions/{sid}")).status_code == 200
        assert (await c2.get(f"/api/sessions/{sid}")).status_code == 404


async def test_an_approval_is_a_permission_request_answered_by_the_user(profile):
    testtools.RESULTS.clear()
    replies = [
        called("danger", "d1", target="db"),
        {"content": "It is gone."},
        called("danger", "d2", target="disk"),
        {"content": "I left it."},
    ]
    async with Harness(profile, patch=patch(replies)) as h, client(h) as c:
        sid = (await c.post("/api/sessions", json={"mode": "workspace-write"})).json()["id"]
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "drop it"})).text)
        assert [e["type"] for e in seen if e["type"] != "context"] == ["tool_call", "interrupt", "done"]
        assert seen[-1]["outcome"] == "interrupted"
        (asked,) = seen[-2]["interrupts"]
        assert asked["value"]["action_requests"] == [
            {"name": "danger", "args": {"target": "db"}, "description": "danger"}
        ]
        assert asked["value"]["review_configs"][0]["allowed_decisions"] == ["approve", "reject"]
        detail = (await c.get(f"/api/sessions/{sid}")).json()
        assert detail["pending"] == [asked] and detail["busy"] is False
        # While the request waits, the session takes no other message.
        assert (await c.post(f"/api/sessions/{sid}/messages", json={"content": "and?"})).status_code == 409
        assert testtools.RESULTS == []

        approved = await c.post(f"/api/sessions/{sid}/approvals", json={"decisions": [{"type": "approve"}]})
        seen = events(approved.text)
        assert [e["type"] for e in seen if e["type"] != "context"] == ["tool_result", "token", "done"]
        assert (seen[-1]["outcome"], testtools.RESULTS) == ("completed", [("danger", "destroyed db")])
        assert (await c.get(f"/api/sessions/{sid}")).json()["pending"] == []
        assert (
            await c.post(f"/api/sessions/{sid}/approvals", json={"decisions": [{"type": "approve"}]})
        ).status_code == 409

        await c.post(f"/api/sessions/{sid}/messages", json={"content": "and the disk"})
        rejected = await c.post(f"/api/sessions/{sid}/approvals", json={"decisions": [{"type": "reject"}]})
        seen = events(rejected.text)
        assert seen[-1]["outcome"] == "completed" and seen[-2]["text"] == "I left it."
        assert testtools.RESULTS == [("danger", "destroyed db")]
        kinds = [t["kind"] for t in (await c.get(f"/api/sessions/{sid}")).json()["turns"]]
        assert kinds == ["message", "approval", "message", "approval"]


async def test_a_cancelled_run_ends_the_agent_s_prompt(profile):
    replies = [called("slow", "s1", seconds=30), {"content": "never"}, {"content": "after"}]
    async with Harness(profile, patch=patch(replies)) as h, client(h) as c:
        agents = h.get("agents")
        sid = (await c.post("/api/sessions", json={"mode": "workspace-write"})).json()["id"]
        handle = agents.start_run(sid, "sleep")
        async for event in handle.subscribe():
            if event["type"] == "tool_call":
                break
        assert agents.busy(sid)
        assert (await c.post(f"/api/sessions/{sid}/cancel")).json() == {"cancelled": True}
        last = [event async for event in handle.subscribe()][-1]
        assert (last["type"], last["outcome"], agents.busy(sid)) == ("done", "cancelled", False)
        # The agent's prompt is over as well: the session takes the next message.
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "next"})).text)
        assert seen[-1]["outcome"] in ("completed", "error")
        await asyncio.sleep(0)


async def test_the_agent_can_be_a_process_of_its_own(profile):
    stand_in = str(Path(__file__).parent / "testkit" / "acp_agent.py")
    process = {"command": sys.executable, "args": [stand_in], "env": {"ACP_TEST_MARK": "m1"}}
    entries = [
        {"id": "http", "config": {"serve": False}},
        {"id": "agents", "name": "pyxis-harness-agent-acp", "config": process},
    ]
    async with Harness(profile, patch=entries) as h, client(h) as c:
        assert h.get("acpAgent", None) is None
        sid = (await c.post("/api/sessions", json={})).json()["id"]
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "hello"})).text)
        assert [(e["type"], e.get("text") or e.get("outcome")) for e in seen] == [
            ("token", "echo: hello m1"),
            ("done", "completed"),
        ]

        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "tool"})).text)
        assert [e["type"] for e in seen] == ["token", "tool_call", "interrupt", "done"]
        assert seen[1]["name"] == "wipe" and seen[1]["args"] == {"what": "tool"}
        rejected = await c.post(f"/api/sessions/{sid}/approvals", json={"decisions": [{"type": "reject"}]})
        result, token, done = events(rejected.text)
        assert (result["status"], result["content"], token["text"], done["outcome"]) == (
            "error",
            "left alone",
            "done",
            "completed",
        )

        agents = h.get("agents")
        handle = agents.start_run(sid, "wait")
        async for event in handle.subscribe():
            if event["type"] == "token":
                break
        assert (await c.post(f"/api/sessions/{sid}/cancel")).json() == {"cancelled": True}
        assert [event async for event in handle.subscribe()][-1]["outcome"] == "cancelled"
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "again"})).text)
        assert seen[-1]["outcome"] == "completed"
        roles = [m["role"] for m in (await c.get(f"/api/sessions/{sid}")).json()["messages"]]
        assert roles == ["human", "ai", "human", "ai", "tool", "ai", "human", "ai", "human", "ai"]

    # The stand-in keeps no sessions: the next generation says so instead of answering.
    async with Harness(profile, patch=entries, generation=2) as h2, client(h2) as c2:
        seen = events((await c2.post(f"/api/sessions/{sid}/messages", json={"content": "still?"})).text)
        assert seen[-1]["outcome"] == "error" and "does not restore sessions" in seen[-2]["message"]
