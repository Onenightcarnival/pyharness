"""Configuration given to ACP engines: the registry's model routes, MCP servers and skills."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import yaml

from pyxis_harness import Harness, Profile
from pyxis_harness_acp_config import (
    Delivery,
    acp_servers,
    chosen_model,
    enabled_servers,
    harness_patch,
    model_env,
    selected,
)
from pyxis_harness_acp_config.skills import MARK, listing, sync
from pyxis_harness_llm import LLMConfig
from pyxis_harness_mcp_servers import Config as McpConfig

STAND_IN = str(Path(__file__).parent / "testkit" / "acp_agent.py")
ROUTES = {
    "default": "local:small",
    "retry": {"max_retries": 3},
    "providers": {
        "local": {
            "protocol": "openai-chat",
            "title": "Local",
            "base_url": "http://127.0.0.1:1/v1",
            "models": [{"id": "small"}, {"id": "large", "context_window": 1000}],
        },
        "claude": {"protocol": "anthropic-messages", "models": [{"id": "opus"}]},
    },
}
SERVERS = {
    "files": {
        "command": "mcp-files",
        "args": ["--root", "/x"],
        "env": {"A": "1", "TOKEN": "${credential:FILES_TOKEN}"},
    },
    "search": {"url": "https://example.test/mcp", "headers": {"X": "y"}},
    "stream": {"url": "https://example.test/sse", "transport": "sse"},
    "off": {"command": "never", "enabled": False},
}


def servers(listed: dict | None = None) -> SimpleNamespace:
    """A registry of MCP servers as the delivery rules read it."""
    return SimpleNamespace(config=McpConfig.model_validate({"servers": SERVERS if listed is None else listed}))


def stored(values: dict[str, str]):
    return values.get


def registry(keys: dict[str, str] | None = None, routes: dict | None = None) -> SimpleNamespace:
    """A model registry as the delivery rules read it: its configuration, its keys, its routes' addresses."""
    config = LLMConfig.model_validate(ROUTES if routes is None else routes)
    keys = keys or {}

    def api_key_for(route: str, cfg: object = None) -> tuple[str | None, dict]:
        reference = f"{route.upper()}_API_KEY"
        return keys.get(route), {"reference": reference, "configured": route in keys}

    def describe_route(route: str) -> dict:
        return {"effective_base_url": config.providers[route].base_url or f"https://{route}.example/v1"}

    return SimpleNamespace(
        config=config, default=config.default, api_key_for=api_key_for, describe_route=describe_route
    )


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def test_an_engine_starts_with_the_named_model_else_the_registry_s_default():
    assert chosen_model(registry(), Delivery()) == ("local", "small")
    assert chosen_model(registry(), Delivery(model="claude:opus")) == ("claude", "opus")
    assert chosen_model(registry(routes={}), Delivery()) is None and chosen_model(None, Delivery(model="a:b")) is None
    assert selected(None, ["a", "b"]) == ["a", "b"] and selected(["b", "z"], ["a", "b"]) == ["b"]


def test_a_harness_engine_gets_a_patch_its_own_plugins_accept():
    given = Delivery(model="local:large", mcp=["files", "search", "off"])
    ops, env = harness_patch(given, registry({"local": "sk-1"}), servers(), stored({"FILES_TOKEN": "t-1"}))
    llm, mcp = ops
    assert (llm["id"], llm.get("merge")) == ("llm", None) and (mcp["id"], mcp["merge"]) == ("mcp", True)
    routes = LLMConfig.model_validate(llm["config"])
    assert routes.default == "local:large" and list(routes.providers) == ["local", "claude"]
    assert routes.retry is not None and routes.retry.max_retries == 3
    local = routes.providers["local"]
    assert (local.protocol, local.base_url, local.api_key_env) == (
        "openai-chat",
        "http://127.0.0.1:1/v1",
        "LOCAL_API_KEY",
    )
    assert [(m.id, m.context_window) for m in local.models] == [("small", None), ("large", 1000)]
    assert routes.providers["claude"].api_key_env is None
    # The servers go as they are written, the disabled one not at all; every secret travels by the environment.
    written = McpConfig.model_validate(mcp["config"]).servers
    assert list(written) == ["files", "search"]
    assert written["files"].env == {"A": "1", "TOKEN": "${credential:FILES_TOKEN}"}
    assert (written["search"].url, written["search"].headers) == ("https://example.test/mcp", {"X": "y"})
    assert env == {"LOCAL_API_KEY": "sk-1", "FILES_TOKEN": "t-1"}
    assert "sk-1" not in json.dumps(ops) and "t-1" not in json.dumps(ops)
    # Nothing configured: the engine's profile keeps what it has.
    assert harness_patch(Delivery(), registry(routes={}), servers({}), stored({})) == ([], {})
    assert harness_patch(Delivery(), None, None, stored({})) == ([], {})
    assert [op["id"] for op in harness_patch(Delivery(mcp=[]), registry(), servers(), stored({}))[0]] == ["llm"]
    assert list(enabled_servers(servers(), Delivery())) == ["files", "search", "stream"]


def test_another_agent_gets_its_model_by_environment_and_its_servers_by_the_protocol():
    template = {"X_URL": "{base_url}", "X_KEY": "{api_key}", "X_MODEL": "{route}/{model}", "X_FIXED": "1"}
    env = model_env(Delivery(model="local:large", model_env=template), registry({"local": "sk-1"}))
    assert env == {"X_URL": "http://127.0.0.1:1/v1", "X_KEY": "sk-1", "X_MODEL": "local/large", "X_FIXED": "1"}
    # A value that is not there leaves its variable out; a route without an address has its type's.
    assert model_env(Delivery(model="claude:opus", model_env=template), registry()) == {
        "X_URL": "https://claude.example/v1",
        "X_MODEL": "claude/opus",
        "X_FIXED": "1",
    }
    assert model_env(Delivery(model_env=template), registry(routes={})) == {}

    given, left = acp_servers(Delivery(), servers(), stored({"FILES_TOKEN": "t-1"}), http=True, sse=False)
    assert [(s.name, type(s).__name__) for s in given] == [("files", "McpServerStdio"), ("search", "HttpMcpServer")]
    # A credential template is filled in on the way; a transport the agent does not take leaves the server out.
    assert (given[0].command, given[0].args, [(e.name, e.value) for e in given[0].env]) == (
        "mcp-files",
        ["--root", "/x"],
        [("A", "1"), ("TOKEN", "t-1")],
    )
    assert [(h.name, h.value) for h in given[1].headers] == [("X", "y")] and left == ["stream"]
    # A server whose credential is not set is left out.
    given, left = acp_servers(Delivery(mcp=["stream", "files"]), servers(), stored({}), http=False, sse=True)
    assert ([s.name for s in given], left) == (["stream"], ["files"])
    assert acp_servers(Delivery(), None, stored({}), http=True, sse=True) == ([], [])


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


def composed(engines: dict, routes: dict | None = None) -> list[dict]:
    return [
        {"id": "http", "merge": True, "config": {"serve": False}},
        {"id": "agents", "merge": True, "config": {"engines": engines}},
        *([{"id": "llm", "merge": True, "config": routes}] if routes else []),
    ]


async def test_the_workbench_has_the_model_settings_and_the_model_menu_of_any_client(acp):
    async with Harness(acp, patch=composed({})) as h:
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
            assert h.get("llm").name == "pyxis-harness-models"
            assert (await c.get("/api/health")).json()["features"]["models"] is True
            assert (await c.get("/api/models")).json() == {"default": None, "groups": []}
            route = {"protocol": "openai-chat", "base_url": "http://127.0.0.1:1/v1", "api_key": "sk-test"}
            saved = await c.put(
                "/api/settings/models/local", json={**route, "models": [{"id": "small"}, {"id": "large"}]}
            )
            assert saved.status_code == 200 and saved.json()["default"] == "local:small"
            assert "sk-test" not in saved.text and saved.json()["route"]["api_key"]["configured"] is True
            listed = (await c.get("/api/models")).json()
            assert [m["spec"] for g in listed["groups"] for m in g["models"]] == ["local:small", "local:large"]
            assert (await c.put("/api/settings/models", json={"default": "local:large"})).json()[
                "default"
            ] == "local:large"
            # The Configuration page offers the same models for an engine's start.
            assert (await c.get("/api/acp-config")).json()["models"] == {
                "default": "local:large",
                "specs": ["local:small", "local:large"],
            }
            # The MCP page and the Skills page are those of any client too.
            assert (await c.get("/api/config-center/mcp")).json()["servers"] == {}
            saved = await c.put("/api/settings/mcp", json={"servers": {"files": {"command": "mcp-files"}}})
            assert saved.json()["application"] == "saved"  # servers are data here: no restart
            listed = (await c.get("/api/config-center/mcp")).json()["servers"]
            assert (listed["files"]["command"], listed["files"]["state"]) == ("mcp-files", "engine")
            assert (await c.get("/api/config-center/skills")).json()["skills"] == []
            assert (await c.get("/api/acp-config")).json()["mcp"] == ["files"]
            # A test of the route asks its endpoint: here no one listens.
            probe = await c.post("/api/settings/models/local/test", json={"model": "small"})
            assert probe.json()["ok"] is False and "Connect" in probe.json()["error"]
    saved = next(op for op in yaml.safe_load(acp.patch_path.read_text()) if op["id"] == "llm")["config"]
    assert saved["default"] == "local:large" and "sk-test" not in acp.patch_path.read_text()


async def test_what_is_defined_once_reaches_an_engine_when_it_starts(acp, tmp_path):
    theirs = tmp_path / "their-skills"
    engines = {"stand-in": {"command": sys.executable, "args": [STAND_IN]}}
    async with Harness(acp, patch=composed(engines, ROUTES)) as h:
        acp.credentials.set("LOCAL_API_KEY", "sk-test")
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
            view = (await c.get("/api/acp-config")).json()
            assert (view["mcp"], view["skills"]["items"]) == ([], [])
            assert [(e["id"], e["provided"], e["delivered"], e["current"]) for e in view["engines"]] == [
                ("stand-in", True, None, False)
            ]
            skills = Path((await c.get("/api/config-center/skills")).json()["directory"])
            assert skills == Path(view["skills"]["directory"])
            (skills / "review").mkdir(parents=True)
            (skills / "review" / "SKILL.md").write_text("---\ndescription: Review a change\n---", "utf-8")
            files = {"command": "mcp-files", "args": ["--root", "/x"], "env": {"TOKEN": "${credential:FILES_TOKEN}"}}
            listed = {"files": files, "off": {"command": "x", "enabled": False}}
            await c.put("/api/settings/mcp", json={"servers": listed})
            await c.put("/api/config-center/mcp/credentials", json={"reference": "FILES_TOKEN", "value": "t-1"})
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
            assert h.get("acpConfig").delivered["stand-in"]["mcp_left"] == []
            assert (theirs / "review" / "SKILL.md").is_file()
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert engine["current"] is True and engine["connected"] is True
            assert (engine["delivered"]["adapter"], engine["delivered"]["env"], engine["delivered"]["mcp"]) == (
                "env",
                ["TEST_KEY", "TEST_MODEL", "TEST_URL"],
                ["files"],
            )
            assert (engine["delivered"]["model"], engine["delivered"]["skills"]["delivered"]) == (
                "local:large",
                ["review"],
            )

            # A change waits for the engine's next start, a change of the models in Settings as well.
            await c.put("/api/settings/models", json={"default": "local:large"})
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert engine["current"] is False
            await c.put("/api/acp-config/engines/stand-in", json={"delivery": {**delivery, "model": "local:small"}})
            (engine,) = (await c.post("/api/acp-config/engines/stand-in/apply")).json()["engines"]
            assert engine["current"] is True and engine["connected"] is True
            sid = (await c.post("/api/sessions", json={})).json()["id"]
            seen = events((await c.post(f"/api/sessions/{sid}/messages", json={"content": "given"})).text)
            assert '"TEST_MODEL": "small"' in "".join(e.get("text", "") for e in seen)

    # The definitions are the profile's: the next generation has them.
    async with Harness(acp, patch=composed(engines, ROUTES), generation=2) as h2:
        assert h2.get("acpConfig").config.engines["stand-in"].skills_dir == str(theirs)
        assert list(h2.get("mcp").config.servers) == ["files", "off"]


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


def own_engine(home: Path, state: Path, patch: Path) -> dict:
    """The harness's own engine as an engine of the workbench: `pyh acp` on the profile `engine`."""
    serve = ["acp", "--profile", "engine", "--patch", str(patch), "--data", str(state)]
    return {
        "command": sys.executable,
        "args": ["-m", "pyxis_harness.cli", "--home", str(home), *serve],
        "env": {"PYH_HOME": str(home), "PYTHONPATH": str(Path(__file__).parent)},
        "harness": True,
    }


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
    async with Harness(acp, patch=composed({"own": own_engine(home, state, tmp_path / "model.yaml")})) as h:
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=120) as c:
            skills = Path((await c.get("/api/config-center/skills")).json()["directory"])
            (skills / "review").mkdir(parents=True)
            (skills / "review" / "SKILL.md").write_text("---\ndescription: Review a change\n---", "utf-8")
            server = {"command": sys.executable, "args": [str(Path(STAND_IN).with_name("mcp_server.py"))]}
            await c.put("/api/settings/mcp", json={"servers": {"demo": server}})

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


async def test_a_session_s_model_is_the_one_chosen_for_it(home, tmp_path):
    # The routes are the workbench's; the engine has them by its patch, and each session names its model.
    Profile.init("engine", template="web", home=str(home))
    acp = Profile.init("acp", home=str(home))
    replies = [{"content": "I am {model}"}] * 4
    scripted = [
        {"id": "scripted", "name": "testkit.scripted", "after": "llm", "config": {"replies": replies, "stream": True}}
    ]
    (tmp_path / "model.yaml").write_text(yaml.safe_dump(scripted), encoding="utf-8")
    routes = {"default": "scripted:a", "providers": {"scripted": {"models": [{"id": "a"}, {"id": "b"}]}}}
    own = own_engine(home, Path(acp.data) / "own" / "agent", tmp_path / "model.yaml")
    async with Harness(acp, patch=composed({"own": own}, routes)) as h:
        transport = httpx.ASGITransport(app=h.get("http").app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=120) as c:

            async def says(session: str) -> str:
                reply = await c.post(f"/api/sessions/{session}/messages", json={"content": "who"})
                return "".join(e["text"] for e in events(reply.text) if e["type"] == "token")

            first = (await c.post("/api/sessions", json={})).json()["id"]
            assert await says(first) == "I am a"  # the default
            assert (await c.put(f"/api/sessions/{first}/model", json={"model": "scripted:b"})).status_code == 200
            assert await says(first) == "I am b"
            second = (await c.post("/api/sessions", json={"model": "scripted:b"})).json()["id"]
            assert await says(second) == "I am b"
            turns = (await c.get(f"/api/sessions/{first}")).json()["turns"]
            assert [turn["model"] for turn in turns] == [None, "scripted:b"]
            # A model added in Settings afterwards: the engine is started over with it when a session next
            # needs the engine, and the session goes on from its checkpoints.
            h.get("llm").update(providers={"scripted": {"models": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}})
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert engine["current"] is False
            await c.put(f"/api/sessions/{first}/model", json={"model": "scripted:c"})
            assert await says(first) == "I am c"
            (engine,) = (await c.get("/api/acp-config")).json()["engines"]
            assert engine["current"] is True
            assert await says(second) == "I am b"  # the other session was loaded again too
            roles = [m["role"] for m in (await c.get(f"/api/sessions/{first}")).json()["messages"]]
            assert roles == ["human", "ai"] * 3
