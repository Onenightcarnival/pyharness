"""Configuration given to ACP engines: model services, MCP servers and skills, each engine in its own way."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
import yaml

from pyxis_harness import Harness, Profile
from pyxis_harness_acp_config import (
    Config,
    Delivery,
    acp_servers,
    chosen_model,
    harness_patch,
    key_reference,
    model_env,
    selected,
)
from pyxis_harness_acp_config.skills import MARK, listing, sync
from pyxis_harness_llm import LLMConfig
from pyxis_harness_mcp.config import Config as McpConfig

STAND_IN = str(Path(__file__).parent / "testkit" / "acp_agent.py")
CONFIG = Config.model_validate(
    {
        "models": {
            "local": {"title": "Local", "base_url": "http://127.0.0.1:1/v1", "models": ["small", "large"]},
            "claude": {"protocol": "anthropic-messages", "models": ["opus"]},
        },
        "mcp": {
            "files": {"command": "mcp-files", "args": ["--root", "/x"], "env": {"A": "1"}},
            "search": {"url": "https://example.test/mcp", "headers": {"X": "y"}},
            "stream": {"url": "https://example.test/sse", "transport": "sse"},
        },
    }
)


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def test_an_engine_s_model_is_the_named_one_else_the_first():
    assert chosen_model(CONFIG, Delivery()) == ("local", "small")
    assert chosen_model(CONFIG, Delivery(model="local:large")) == ("local", "large")
    assert chosen_model(CONFIG, Delivery(model="claude")) == ("claude", "opus")
    assert chosen_model(CONFIG, Delivery(model="gone:x")) == ("local", "small")
    assert chosen_model(Config(), Delivery()) is None
    assert selected(None, ["a", "b"]) == ["a", "b"] and selected(["b", "z"], ["a", "b"]) == ["b"]
    assert key_reference("my-local") == "ACP_MODEL_MY_LOCAL_API_KEY"


def test_a_harness_engine_gets_a_patch_its_own_plugins_accept():
    llm, mcp = harness_patch(CONFIG, Delivery(model="local:large", mcp=["files", "search"]))
    assert (llm["id"], llm.get("merge")) == ("llm", None) and (mcp["id"], mcp["merge"]) == ("mcp", True)
    routes = LLMConfig.model_validate(llm["config"])
    assert routes.default == "local:large" and list(routes.providers) == ["local", "claude"]
    local = routes.providers["local"]
    assert (local.protocol, local.base_url, local.api_key_env) == (
        "openai-chat",
        "http://127.0.0.1:1/v1",
        "ACP_MODEL_LOCAL_API_KEY",
    )
    assert [m.id for m in local.models] == ["small", "large"] and local.api_key is None
    servers = McpConfig.model_validate(mcp["config"]).servers
    assert (servers["files"].command, servers["files"].args, servers["files"].env) == (
        "mcp-files",
        ["--root", "/x"],
        {"A": "1"},
    )
    assert (servers["search"].url, servers["search"].transport) == ("https://example.test/mcp", "streamable_http")
    # Nothing defined: the engine's profile keeps what it has.
    assert harness_patch(Config(), Delivery()) == []
    assert [op["id"] for op in harness_patch(CONFIG, Delivery(mcp=[]))] == ["llm"]


def test_another_agent_gets_its_model_by_environment_and_its_servers_by_the_protocol():
    template = {"X_URL": "{base_url}", "X_KEY": "{api_key}", "X_MODEL": "{service}/{model}", "X_FIXED": "1"}
    env = model_env(CONFIG, Delivery(model="local:large", model_env=template), {"local": "sk-1"})
    assert env == {"X_URL": "http://127.0.0.1:1/v1", "X_KEY": "sk-1", "X_MODEL": "local/large", "X_FIXED": "1"}
    # A value that is not there leaves its variable out.
    assert model_env(CONFIG, Delivery(model="claude", model_env=template), {}) == {
        "X_MODEL": "claude/opus",
        "X_FIXED": "1",
    }
    assert model_env(Config(), Delivery(model_env=template), {}) == {}

    servers = acp_servers(CONFIG, Delivery(), http=True, sse=False)
    assert [(s.name, type(s).__name__) for s in servers] == [("files", "McpServerStdio"), ("search", "HttpMcpServer")]
    assert (servers[0].command, servers[0].args, [(e.name, e.value) for e in servers[0].env]) == (
        "mcp-files",
        ["--root", "/x"],
        [("A", "1")],
    )
    assert [(h.name, h.value) for h in servers[1].headers] == [("X", "y")]
    assert [s.name for s in acp_servers(CONFIG, Delivery(mcp=["stream", "files"]), http=False, sse=True)] == [
        "stream",
        "files",
    ]


def test_skills_are_copied_and_only_what_was_copied_is_replaced_or_removed(tmp_path):
    source, target = tmp_path / "skills", tmp_path / "theirs"
    for name, description in (("review", "Review a change"), ("notes", "Keep notes")):
        (source / name).mkdir(parents=True)
        (source / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\nbody", "utf-8")
    (source / "review" / "check.py").write_text("print(1)", "utf-8")
    (source / "empty").mkdir()
    assert listing(source) == [
        {"name": "notes", "description": "Keep notes"},
        {"name": "review", "description": "Review a change"},
    ]
    (target / "own").mkdir(parents=True)
    (target / "own" / "SKILL.md").write_text("theirs", "utf-8")
    (target / "notes").mkdir()
    (target / "notes" / "SKILL.md").write_text("their notes", "utf-8")

    assert sync(source, ["review", "notes", "gone"], target) == {
        "delivered": ["review"],
        "kept": ["notes"],
        "removed": [],
    }
    assert (target / "review" / "check.py").is_file() and (target / "review" / MARK).is_file()
    assert (target / "notes" / "SKILL.md").read_text("utf-8") == "their notes"
    (source / "review" / "SKILL.md").write_text("---\ndescription: v2\n---", "utf-8")
    assert sync(source, ["review"], target)["delivered"] == ["review"]
    assert "v2" in (target / "review" / "SKILL.md").read_text("utf-8")
    assert sync(source, [], target) == {"delivered": [], "kept": [], "removed": ["review"]}
    assert sorted(p.name for p in target.iterdir()) == ["notes", "own"]


@pytest.fixture
def acp(home):
    return Profile.init("acp", home=str(home))


def composed(engines: dict) -> list[dict]:
    return [
        {"id": "http", "merge": True, "config": {"serve": False}},
        {"id": "agents", "merge": True, "config": {"engines": engines}},
    ]


async def test_what_is_defined_once_reaches_an_engine_when_it_starts(acp, tmp_path):
    theirs = tmp_path / "their-skills"
    async with Harness(acp, patch=composed({"stand-in": {"command": sys.executable, "args": [STAND_IN]}})) as h:
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
            view = (await c.get("/api/acp-config")).json()
            assert (view["models"], view["mcp"], view["skills"]["items"]) == ({}, {}, [])
            assert [(e["id"], e["provided"], e["delivered"], e["current"]) for e in view["engines"]] == [
                ("stand-in", True, None, False)
            ]
            skills = Path(view["skills"]["directory"])
            (skills / "review").mkdir(parents=True)
            (skills / "review" / "SKILL.md").write_text("---\ndescription: Review a change\n---", "utf-8")

            model = {
                "title": "Local",
                "base_url": "http://127.0.0.1:1/v1",
                "models": ["small", "large"],
                "api_key": "sk-test",
            }
            view = (await c.put("/api/acp-config/models/local", json=model)).json()
            assert view["models"]["local"]["key"] == {"configured": True} and "sk-test" not in json.dumps(view)
            assert acp.credentials.get("ACP_MODEL_LOCAL_API_KEY") == "sk-test"
            assert (await c.put("/api/acp-config/models/Bad Name", json=model)).status_code == 422
            await c.put("/api/acp-config/mcp/files", json={"command": "mcp-files", "args": ["--root", "/x"]})
            assert (
                await c.put("/api/acp-config/mcp/both", json={"command": "x", "url": "http://y"})
            ).status_code == 422
            unknown = await c.put("/api/acp-config/mcp/odd", json={"command": "x", "args": ["${nope}"]})
            assert unknown.status_code == 422 and "variable" in unknown.json()["detail"]
            delivery = {
                "model": "local:large",
                "model_env": {"TEST_URL": "{base_url}", "TEST_KEY": "{api_key}", "TEST_MODEL": "{model}"},
                "skills_dir": str(theirs),
            }
            view = (await c.put("/api/acp-config/engines/stand-in", json={"delivery": delivery})).json()
            assert view["skills"]["items"] == [{"name": "review", "description": "Review a change"}]

            sid = (await c.post("/api/sessions", json={})).json()["id"]
            seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "given"})).text)
            given = json.loads(next(e["text"] for e in seen if e["type"] == "token" and e["text"].startswith("{")))
            assert given == {
                "env": {"TEST_KEY": "sk-test", "TEST_MODEL": "large", "TEST_URL": "http://127.0.0.1:1/v1"},
                "mcp": ["files"],
            }
            assert (theirs / "review" / "SKILL.md").is_file()
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert engine["current"] is True and engine["connected"] is True
            assert (engine["delivered"]["adapter"], engine["delivered"]["env"], engine["delivered"]["mcp"]) == (
                "env",
                ["TEST_KEY", "TEST_MODEL", "TEST_URL"],
                ["files"],
            )
            assert engine["delivered"]["skills"]["delivered"] == ["review"]

            # A change waits for the engine's next start; applying starts it over.
            await c.put("/api/acp-config/engines/stand-in", json={"delivery": {**delivery, "model": "local:small"}})
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert engine["current"] is False
            (engine,) = (await c.post("/api/acp-config/engines/stand-in/apply")).json()["engines"]
            assert engine["current"] is True and engine["connected"] is True
            sid = (await c.post("/api/sessions", json={})).json()["id"]
            seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "given"})).text)
            assert '"TEST_MODEL": "small"' in "".join(e.get("text", "") for e in seen)

            assert (await c.delete("/api/acp-config/models/local")).json()["models"] == {}
            assert acp.credentials.get("ACP_MODEL_LOCAL_API_KEY") is None

    # The definitions are the profile's: the next generation has them.
    async with Harness(
        acp, patch=composed({"stand-in": {"command": sys.executable, "args": [STAND_IN]}}), generation=2
    ) as h2:
        config = h2.get("acpConfig").config
        assert list(config.mcp) == ["files"] and config.engines["stand-in"].skills_dir == str(theirs)


async def test_engines_are_added_changed_and_removed_from_the_page(acp):
    async with Harness(acp, patch=composed({})) as h:
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
            assert (await c.get("/api/acp-config")).json()["engines"] == []
            assert (await c.post("/api/sessions", json={})).status_code == 422
            engine = {"title": "Stand-in", "command": sys.executable, "args": [STAND_IN]}
            view = (await c.put("/api/acp-config/engines/mine", json={"engine": engine})).json()
            assert [(e["id"], e["title"], e["provided"], e["command"]) for e in view["engines"]] == [
                ("mine", "Stand-in", False, sys.executable)
            ]
            assert (await c.put("/api/acp-config/engines/Bad", json={"engine": engine})).status_code == 422
            assert (await c.put("/api/acp-config/engines/none", json={"engine": {}})).status_code == 422
            sid = (await c.post("/api/sessions", json={})).json()["id"]
            seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "hi"})).text)
            assert seen[-1]["outcome"] == "completed"
            # Changing how it is started ends its process; the next use starts it with the new settings.
            changed = {**engine, "env": {"ACP_TEST_MARK": "m2"}}
            (row,) = (await c.put("/api/acp-config/engines/mine", json={"engine": changed})).json()["engines"]
            assert (row["connected"], row["env"]) == (False, {"ACP_TEST_MARK": "m2"})
            sid = (await c.post("/api/sessions", json={})).json()["id"]
            seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "hi"})).text)
            assert seen[0]["text"] == "echo: hi m2"
    saved = yaml.safe_load(acp.patch_path.read_text())
    assert next(op for op in saved if op["id"] == "agents")["config"]["engines"]["mine"]["env"] == {
        "ACP_TEST_MARK": "m2"
    }

    async with Harness(acp, patch=composed({}), generation=2) as h2:
        transport = httpx.ASGITransport(app=h2.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
            assert [e["id"] for e in (await c.get("/api/acp-config")).json()["engines"]] == ["mine"]
            assert (await c.delete("/api/acp-config/engines/mine")).json()["engines"] == []
            assert (await c.delete("/api/acp-config/engines/mine")).status_code == 422
    saved = yaml.safe_load(acp.patch_path.read_text())
    assert next(op for op in saved if op["id"] == "agents")["config"].get("engines") == {}


async def test_the_harness_s_own_engine_takes_what_it_is_given_as_a_patch(home, tmp_path):
    Profile.init("engine", template="web", home=str(home))
    acp = Profile.init("acp", home=str(home))
    state = Path(acp.data) / "own" / "agent"
    add = {"content": "", "tool_calls": [{"name": "demo_add", "args": {"a": 2, "b": 3}, "id": "m1"}]}
    scripted = {"replies": [add, {"content": "5"}], "stream": True}
    model = [
        {"id": "scripted", "name": "testkit.scripted", "after": "llm", "config": scripted},
        {"id": "llm", "config": {"default": "scripted:test"}},
    ]
    (tmp_path / "model.yaml").write_text(yaml.safe_dump(model), encoding="utf-8")
    serve = ["acp", "--profile", "engine", "--patch", str(tmp_path / "model.yaml"), "--data", str(state)]
    own = {
        "command": sys.executable,
        "args": ["-m", "pyxis_harness.cli", "--home", str(home), *serve],
        "env": {"PYH_HOME": str(home), "PYTHONPATH": str(Path(__file__).parent)},
        "harness": True,
    }
    async with Harness(acp, patch=composed({"own": own})) as h:
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=120) as c:
            skills = Path((await c.get("/api/acp-config")).json()["skills"]["directory"])
            (skills / "review").mkdir(parents=True)
            (skills / "review" / "SKILL.md").write_text("---\ndescription: Review a change\n---", "utf-8")
            server = {"command": sys.executable, "args": [str(Path(STAND_IN).with_name("mcp_server.py"))]}
            await c.put("/api/acp-config/mcp/demo", json=server)

            sid = (await c.post("/api/sessions", json={"mode": "full-access"})).json()["id"]
            # Its process was started with the patch, and its user skills hold the skill.
            patch = yaml.safe_load((Path(acp.data) / "own" / "delivered.patch.yaml").read_text())
            assert [(op["id"], list(op["config"]["servers"])) for op in patch] == [("mcp", ["demo"])]
            assert (state / "toolkit" / "skills" / "review" / "SKILL.md").is_file()
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert (engine["harness"], engine["current"]) == (True, True)
            assert (engine["delivered"]["adapter"], engine["delivered"]["patch"]) == ("harness", ["mcp"])
            assert engine["delivered"]["skills"]["delivered"] == ["review"]
            # The MCP server it was given is one of the engine's tools.
            seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "add 2 and 3"})).text)
            results = [e for e in seen if e["type"] == "tool_result"]
            assert [(e["status"], "5" in e["content"]) for e in results] == [("success", True)], seen
            assert seen[-1]["outcome"] == "completed"
