"""Sessions and runs over the Agent Client Protocol: the harness's graphs behind ``deepagents-acp``."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from acp.schema import FileEditToolCallContent, ToolCallLocation, ToolCallStart

from pyxis_harness import Harness, Profile
from pyxis_harness_acp_client import AcpClientConfig, Steps, Transcript, events_of
from pyxis_harness_acp_server import pipe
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
        {"id": "acp-server", "name": "pyxis-harness-acp-server", "after": "agent-loop"},
        {
            "id": "agents",
            "name": "pyxis-harness-acp-client",
            "config": {"engines": {"harness": {"service": "acpAgent"}}},
        },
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


def test_a_tool_call_says_its_kind_its_file_and_its_edit():
    def call(**fields):
        update = ToolCallStart(session_update="tool_call", tool_call_id="t", title="Edit `/a.py`", **fields)
        (event,) = events_of(update, {})
        return {k: v for k, v in event.items() if k not in ("type", "id", "name")}

    assert call(kind="other", raw_input={"q": 1}) == {"args": {"q": 1}}
    assert call(kind="read", raw_input={"file_path": "/a.py"}, locations=[ToolCallLocation(path="/a.py")]) == {
        "args": {"file_path": "/a.py"},
        "kind": "read",
        "path": "/a.py",
    }
    # An edit comes as a diff among the call's content: the arguments an edit has, whatever the agent's raw input.
    diff = FileEditToolCallContent(type="diff", path="/a.py", old_text="x = 1", new_text="x = 2")
    assert call(kind="edit", content=[diff], raw_input={"path": "/a.py", "content": diff}) == {
        "args": {"file_path": "/a.py", "old_string": "x = 1", "new_string": "x = 2"},
        "kind": "edit",
        "path": "/a.py",
    }
    transcript = Transcript()
    transcript.observe(
        {"type": "tool_call", "id": "t", "name": "Edit `/a.py`", "args": {}, "kind": "edit", "path": "/a.py"}
    )
    assert transcript.messages[0]["tool_calls"] == [
        {"id": "t", "name": "Edit `/a.py`", "args": {}, "kind": "edit", "path": "/a.py"}
    ]


def test_the_steps_of_a_run_are_told_from_its_events():
    class Recorder:
        def __init__(self):
            self.steps = []

        def observe_step(self, *, chars, tool_calls, ended):
            self.steps.append((chars, tool_calls))

    recorder = Recorder()
    steps = Steps(recorder)
    run = [
        {"type": "reasoning", "text": "hm"},
        {"type": "token", "text": "look"},
        {"type": "tool_call", "id": "a"},
        {"type": "tool_call", "id": "b"},
        {"type": "tool_result", "id": "a"},
        {"type": "tool_result", "id": "b"},  # the second result of one step ends nothing
        {"type": "tool_call", "id": "c"},
    ]
    for event in run:
        steps.observe(event)
    steps.end()  # the run waits for a permission: the step that asked has ended
    steps.observe({"type": "tool_result", "id": "c"})
    steps.observe({"type": "token", "text": "done."})
    steps.end()
    steps.end()
    assert recorder.steps == [(4, 2), (0, 1), (5, 0)]


async def test_a_message_runs_through_the_protocol_and_the_session_outlasts_a_restart(profile):
    scripted.CALLS.clear()
    testtools.RESULTS.clear()
    replies = [called("shout", "c1", text="hi"), {"content": "done: HI"}]
    later = {2: [{"content": "still here"}]}
    async with Harness(profile, patch=patch(replies, later)) as h, client(h) as c:
        assert h.get("agents").name == "pyxis-harness-acp-client" and h.get("acpAgent") is not None
        session = (await c.post("/api/sessions", json={"mode": "workspace-write"})).json()
        sid = session["id"]
        assert (session["mode"], session["preset"], session["temporary"]) == ("workspace-write", None, False)
        assert session["engine"] == "harness"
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
        # The model's steps are told from the events: the call, then the answer. The protocol carries no token usage.
        assert (turn["stats"]["steps"], turn["stats"]["usage_steps"]) == (2, 0)
        assert [(r["t"], r.get("tool_calls")) for r in turn["records"] if r["t"] == "step"] == [
            ("step", 1),
            ("step", 0),
        ]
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
    engine = {"command": sys.executable, "args": [stand_in], "env": {"ACP_TEST_MARK": "m1"}}
    process = {"engines": {"stand-in": engine}}
    entries = [
        {"id": "http", "config": {"serve": False}},
        {"id": "agents", "name": "pyxis-harness-acp-client", "config": process},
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

        # An agent that sends no result for a call: an edit shown as a diff is over when the agent goes on,
        # any other call when the prompt ends. Each is a step of the turn.
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "amend"})).text)
        shown = [(e["type"], e.get("id") or e.get("text"), e.get("status")) for e in seen[:-1]]
        assert shown == [
            ("token", "echo: amend m1", None),
            ("tool_call", "e1", None),
            ("tool_result", "e1", "success"),
            ("token", "amended", None),
            ("tool_call", "s1", None),
            ("tool_result", "s1", "success"),
        ]
        edit = seen[1]
        assert (edit["kind"], edit["path"], edit["args"]["new_string"]) == ("edit", "/a.py", "x = 2")
        assert seen[-1]["extras"]["turn"]["stats"]["steps"] == 2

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
        assert roles == [
            *["human", "ai", "human", "ai", "tool", "ai"],
            *["human", "ai", "tool", "ai", "tool"],
            *["human", "ai", "human", "ai"],
        ]

    # The stand-in keeps no sessions: the next generation says so instead of answering.
    async with Harness(profile, patch=entries, generation=2) as h2, client(h2) as c2:
        seen = events((await c2.post(f"/api/sessions/{sid}/messages", json={"content": "still?"})).text)
        assert seen[-1]["outcome"] == "error" and "does not restore sessions" in seen[-2]["message"]


async def test_each_engine_keeps_its_sessions_in_its_own_directory(profile):
    stand_in = str(Path(__file__).parent / "testkit" / "acp_agent.py")
    engines = {
        "harness": {"service": "acpAgent", "title": "The harness"},
        "stand-in": {"command": sys.executable, "args": [stand_in]},
    }
    entries = [*patch([{"content": "from the graph"}])[:-1]]
    entries.append({"id": "agents", "name": "pyxis-harness-acp-client", "config": {"engines": engines}})
    async with Harness(profile, patch=entries) as h, client(h) as c:
        agents = h.get("agents")
        assert [(e["id"], e["title"], e["kind"], e["connected"], e["default"]) for e in agents.list_engines()] == [
            ("harness", "The harness", "service", False, True),
            ("stand-in", "stand-in", "process", False, False),
        ]
        own = (await c.post("/api/sessions", json={})).json()
        other = (await c.post("/api/sessions", json={"engine": "stand-in"})).json()
        assert (own["engine"], other["engine"]) == ("harness", "stand-in")
        assert (await c.post("/api/sessions", json={"engine": "nope"})).status_code == 422
        # An engine is connected when a session first needs it, and then names its session modes.
        listed = {e["id"]: e for e in agents.list_engines()}
        assert listed["harness"]["connected"] and listed["stand-in"]["connected"]
        assert "workspace-write" in [m["id"] for m in listed["harness"]["modes"]] and listed["stand-in"]["modes"] == []
        assert own["mode"] in [m["id"] for m in listed["harness"]["modes"]] and other["mode"] is None

        seen = events((await c.post(f"/api/sessions/{own['id']}/messages", json={"content": "one"})).text)
        assert [e["text"] for e in seen if e["type"] == "token"] == ["from the graph"]
        seen = events((await c.post(f"/api/sessions/{other['id']}/messages", json={"content": "two"})).text)
        assert [e["text"] for e in seen if e["type"] == "token"] == ["echo: two "]
        assert {s["id"] for s in (await c.get("/api/sessions")).json()} == {own["id"], other["id"]}

        data = Path(profile.data)
        for session, engine in ((own, "harness"), (other, "stand-in")):
            home = data / engine
            assert (home / "sessions" / f"{session['id']}.json").is_file()
            assert len(list((home / "transcripts" / session["id"]).glob("*.json"))) == 1
            assert len(list((home / "turns" / session["id"]).glob("*.json"))) == 1
        assert not (data / "harness" / "sessions" / f"{other['id']}.json").exists()

        assert (await c.delete(f"/api/sessions/{other['id']}")).status_code == 200
        assert not (data / "stand-in" / "sessions").exists() and not (data / "stand-in" / "transcripts").exists()
        assert [s["id"] for s in (await c.get("/api/sessions")).json()] == [own["id"]]


def work_tree(directory: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=directory, check=True, capture_output=True)


async def test_a_session_s_workspace_is_the_directory_its_engine_works_in(home, tmp_path):
    # Application C has workspaces without the harness's own engine: the registry, the file routes, changes per turn.
    acp = Profile.init("acp", home=str(home))
    stand_in = str(Path(__file__).parent / "testkit" / "acp_agent.py")
    entries = [
        {"id": "http", "merge": True, "config": {"serve": False}},
        {
            "id": "agents",
            "merge": True,
            "config": {"engines": {"stand-in": {"command": sys.executable, "args": [stand_in]}}},
        },
    ]
    project = tmp_path / "project"
    (project / "src").mkdir(parents=True)
    (project / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    work_tree(project)
    async with Harness(acp, patch=entries) as h, client(h) as c:
        assert (await c.get("/api/health")).json()["features"]["workspaces"] is True
        default = (await c.get("/api/workspaces")).json()["default"]["root"]
        assert Path(default) == (Path(acp.documents) / "default-workspace").resolve()

        plain = (await c.post("/api/sessions", json={})).json()
        placed = (await c.post("/api/sessions", json={"workspace": str(project)})).json()
        assert (plain["workspace"], placed["workspace"]) == (None, str(project.resolve()))
        assert (await c.post("/api/sessions", json={"workspace": str(home)})).status_code == 422  # the harness home
        for session, cwd in ((plain, default), (placed, str(project.resolve()))):
            seen = events((await c.post(f"/api/sessions/{session['id']}/messages", json={"content": "where"})).text)
            assert [e["text"] for e in seen if e["type"] == "token"][-1] == cwd

        # A workspace a session was opened in is remembered: files under the profile's data, no store.
        recent = (await c.get("/api/workspaces")).json()["recent"]
        assert [(w["root"], w["default"]) for w in recent] == [(default, True), (str(project.resolve()), False)]
        assert len(list((Path(acp.data) / "workspaces").glob("*.json"))) == 1
        renamed = await c.put("/api/workspaces", json={"path": str(project), "name": "The project"})
        assert renamed.status_code == 200
        assert (await c.get("/api/workspaces")).json()["recent"][1]["name"] == "The project"

        # The files of a workspace: listed, read, searched and written through the same routes as with the own engine.
        root = {"root": str(project)}
        listed = (await c.get("/api/workspaces/files", params={"path": "/", **root})).json()
        assert [(e["name"], e["dir"], e["hidden"]) for e in listed["entries"]] == [
            (".git", True, True),
            ("src", True, False),
        ]
        read = (await c.get("/api/workspaces/file", params={"path": "/src/a.py", **root})).json()
        assert read["text"] == "x = 1\n"
        found = (await c.get("/api/workspaces/search", params={"q": "a.py", **root})).json()["entries"]
        assert [e["path"] for e in found] == ["/src/a.py"]
        saved = await c.put(
            "/api/workspaces/file", json={"path": "/src/a.py", "text": "x = 2\n", **root, "version": read["version"]}
        )
        assert saved.status_code == 200 and (project / "src" / "a.py").read_text(encoding="utf-8") == "x = 2\n"
        assert (await c.get("/api/workspaces/file", params={"path": "/../cwd", **root})).status_code == 422

        # What the engine changed in a turn of a git work tree, whatever engine it is: snapshots around the turn.
        seen = events((await c.post(f"/api/sessions/{placed['id']}/messages", json={"content": "write"})).text)
        changes = seen[-1]["extras"]["changes"]
        assert [(f["display"], f["status"]) for f in changes["files"]] == [("written.txt", "A")]
        assert (await c.get(f"/api/sessions/{placed['id']}/changes")).json()["changes"][0]["run_id"] == changes[
            "run_id"
        ]

        assert (await c.delete("/api/workspaces", params={"path": str(project)})).json() == {"forgotten": True}
        assert not (Path(acp.data) / "workspaces").exists()


def test_an_engine_is_a_command_or_a_service_under_a_directory_name():
    good = {"engines": {"a-1": {"command": "x"}, "b_2": {"service": "acpAgent"}}, "default": "b_2"}
    assert list(AcpClientConfig.model_validate(good).engines) == ["a-1", "b_2"]
    for bad in (
        {"engines": {"a": {}}},
        {"engines": {"a": {"command": "x", "service": "y"}}},
        {"engines": {"A": {"command": "x"}}},
        {"engines": {"../a": {"command": "x"}}},
        {"engines": {"a": {"command": "x"}}, "default": "b"},
    ):
        with pytest.raises(ValueError):
            AcpClientConfig.model_validate(bad)


ALONE = """
import asyncio, json, sys
from pyxis_harness import Harness, Profile

async def main():
    profile = Profile.init("acp", home=sys.argv[1])
    async with Harness(profile, patch=[{"id": "http", "merge": True, "config": {"serve": False}}]) as h:
        entries = {e["id"]: e["state"] for e in h.loader.snapshot()}
        session_service = h.get("agents").name
    engine = {"langchain", "langchain_core", "langgraph", "deepagents"}
    frameworks = sorted({m.split(".")[0] for m in sys.modules} & engine)
    print(json.dumps({"entries": entries, "service": session_service, "frameworks": frameworks}))

asyncio.run(main())
"""


def test_the_acp_profile_runs_without_the_harness_s_own_engine(tmp_path):
    harness_home, user_home = tmp_path / "pyh", tmp_path / "user"  # the documents lie outside the harness home
    env = {**os.environ, "PYH_HOME": str(harness_home), "HOME": str(user_home)}
    done = subprocess.run(
        [sys.executable, "-c", ALONE, str(harness_home)], capture_output=True, text=True, env=env, check=False
    )
    assert done.returncode == 0, done.stderr[-2000:]
    report = json.loads(done.stdout.strip().splitlines()[-1])
    session = ["llm", "agents", "workspace", "workspace-changes"]
    page = ["market", "http", "api", "web-ui", "mcp", "config-center", "acp-config"]
    assert report["entries"] == dict.fromkeys([*session, *page, "otel", "voice", "livechat"], "active")
    # The page's session service is the ACP client's, and no engine framework is imported to give it.
    assert (report["service"], report["frameworks"]) == ("pyxis-harness-acp-client", [])


async def test_the_harness_s_own_engine_is_an_engine_as_a_process_of_its_own(home, tmp_path):
    # Application B: `pyh acp` serves a profile's own engine on its standard streams.
    Profile.init("engine", template="web", home=str(home))
    acp = Profile.init("acp", home=str(home))
    state = Path(acp.data) / "own" / "agent"

    def engine(name: str, replies: list[dict]) -> dict:
        model = [
            {
                "id": "scripted",
                "name": "testkit.scripted",
                "after": "llm",
                "config": {"replies": replies, "stream": True},
            },
            {"id": "llm", "config": {"default": "scripted:test"}},
            {"id": "testtools", "name": "testkit.tools", "after": "tools"},
        ]
        (tmp_path / name).write_text(yaml.safe_dump(model), encoding="utf-8")
        serve = ["acp", "--profile", "engine", "--patch", str(tmp_path / name), "--data", str(state)]
        return {
            "command": sys.executable,
            "args": ["-m", "pyxis_harness.cli", "--home", str(home), *serve],
            "env": {"PYH_HOME": str(home), "PYTHONPATH": str(Path(__file__).parent)},
        }

    def composed(name: str, replies: list[dict]) -> list[dict]:
        return [
            {"id": "http", "merge": True, "config": {"serve": False}},
            {"id": "agents", "merge": True, "config": {"engines": {"own": engine(name, replies)}}},
        ]

    first = [
        called("shout", "c1", text="hi"),
        {"content": "done: HI"},
        called("danger", "d1", target="db"),
        {"content": "gone"},
    ]
    async with Harness(acp, patch=composed("first.yaml", first)) as h, client(h) as c:
        session = (await c.post("/api/sessions", json={"mode": "workspace-write"})).json()
        sid = session["id"]
        assert (session["engine"], session["mode"]) == ("own", "workspace-write")
        modes = h.get("agents").list_engines()[0]["modes"]
        assert {"read-only", "workspace-write", "full-access"} <= {m["id"] for m in modes}
        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "shout hi"})).text)
        assert [e["type"] for e in seen] == ["tool_call", "tool_result", "token", "done"]
        assert (seen[1]["content"], seen[2]["text"], seen[3]["outcome"]) == ("HI", "done: HI", "completed")

        seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "drop it"})).text)
        assert [e["type"] for e in seen] == ["tool_call", "interrupt", "done"]
        approved = await c.post(f"/api/sessions/{sid}/approvals", json={"decisions": [{"type": "approve"}]})
        seen = events(approved.text)
        assert [e["type"] for e in seen] == ["tool_result", "token", "done"] and seen[0]["content"] == "destroyed db"
        # The engine's own state is in the directory it was given; the harness's records beside it.
        assert (state / "checkpoints.sqlite").is_file() and (
            Path(acp.data) / "own" / "sessions" / f"{sid}.json"
        ).is_file()

    # Another process of the engine loads the session from its checkpoints and goes on in it.
    async with (
        Harness(acp, patch=composed("second.yaml", [{"content": "still here"}]), generation=2) as h2,
        client(h2) as c2,
    ):
        seen = events((await c2.post(f"/api/sessions/{sid}/messages", json={"content": "again"})).text)
        assert [(e["type"], e.get("text") or e.get("outcome")) for e in seen] == [
            ("token", "still here"),
            ("done", "completed"),
        ]
        roles = [m["role"] for m in (await c2.get(f"/api/sessions/{sid}")).json()["messages"]]
        assert roles == ["human", "ai", "tool", "ai", "human", "ai", "tool", "ai", "human", "ai"]
