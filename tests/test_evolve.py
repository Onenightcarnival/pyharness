"""Evolve: the change ledger and its gate, the signals, the agent tools and the routes."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import yaml

from pyxis_harness import Harness, Profile
from pyxis_harness_evolve import Applied, Check, Config, Evolve, EvolveError, File, SignalFeed, SignalLog
from pyxis_harness_evolve.adopt import adoptable
from pyxis_harness_evolve.files import read_directory, write_directory
from pyxis_harness_evolve.gate import format_check, needs_approval, runs_build_code, third_party
from pyxis_harness_evolve.model import SKILL_TEMPLATE_DESCRIPTION
from pyxis_harness_evolve.tools import plugin_template, skill_template
from testkit import scripted

ORIGIN = "http://127.0.0.1:8765"


def skill(name: str = "notes", description: str = "Take meeting notes.", body: str = "1. Listen.") -> dict[str, File]:
    return {"SKILL.md": File(f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n".encode())}


def plugin(
    version: str = "0.1.0", name: str = "pyh-clock", deps: tuple[str, ...] = (), tail: str = ""
) -> dict[str, File]:
    listed = "".join(f'    "{d}",\n' for d in ("pyxis-harness-core>=0.1.0,<0.2.0", *deps))
    text = (
        f'[project]\nname = "{name}"\nversion = "{version}"\ndependencies = [\n{listed}]\n\n'
        '[project.entry-points."pyxis_harness.bundles"]\nclock = "pyh_clock:BUNDLE"\n\n'
        '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n' + tail
    )
    return {"pyproject.toml": File(text.encode()), "pyh_clock/__init__.py": File(b"BUNDLE = None\n")}


class Host:
    """A stand-in for the profile's package management."""

    def __init__(self) -> None:
        self.dists: dict[str, str] = {}
        self.calls: list[tuple] = []
        self.refuse: str | None = None

    async def install(self, name, version, files, *, session):
        self.calls.append(("install", name, version, session))
        if self.refuse:
            return Applied(False, self.refuse)
        self.dists[name] = version
        return Applied(True, restart=True)

    async def remove(self, name, *, session):
        self.calls.append(("remove", name))
        self.dists.pop(name, None)
        return Applied(True, restart=True)

    def installed(self):
        return dict(self.dists)

    def health(self, name):
        return {"state": "ok"}


@pytest.fixture
def host() -> Host:
    return Host()


@pytest.fixture
def store(tmp_path: Path, host: Host) -> Evolve:
    (tmp_path / "user").mkdir()
    return Evolve(tmp_path / "evolve", Config(), host=host, user_skills=lambda: tmp_path / "user")


def by_agent(**extra):
    return {"actor": "agent", "source": "session:s1", **extra}


async def refusal(awaitable) -> str:
    with pytest.raises(EvolveError) as caught:
        await awaitable
    return caught.value.code


# ---------------------------------------------------------------------- skills
async def test_a_skill_change_becomes_a_version_and_rolls_back(store: Evolve, tmp_path: Path):
    live = store.skills.root / "notes" / "SKILL.md"
    first = await store.submit("skill", "notes", skill(), "The user asked for it.", title="Notes", **by_agent(run="r1"))
    assert (first.status, first.version, first.base, first.run) == ("effective", 1, None, "r1")
    assert [c.model_dump(exclude_none=True) for c in first.gate] == [{"check": "format", "outcome": "passed"}]
    assert "1. Listen." in live.read_text()
    assert await refusal(store.submit("skill", "notes", skill(), "Again.", **by_agent())) == "unchanged"

    second = await store.submit("skill", "notes", skill(body="1. Ask first."), "The user corrected it.", **by_agent())
    assert (second.status, second.version, second.base) == ("effective", 2, 1)
    assert "Ask first" in live.read_text()
    listed = store.listing()
    assert listed == [
        {
            "kind": "skill",
            "id": "notes",
            "title": "Notes",
            "effective": 2,
            "previous": 1,
            "versions": 2,
            "pending": 0,
            "paused": False,
        }
    ]
    assert store.skill_revision() == "notes@2"
    files, version = await store.checkout("skill", "notes") or ({}, None)
    assert version == 2 and b"Ask first" in files["SKILL.md"].content
    assert await store.diff(second.id) == [
        {
            "path": "SKILL.md",
            "change": "modified",
            "before": skill()["SKILL.md"].content.decode(),
            "after": skill(body="1. Ask first.")["SKILL.md"].content.decode(),
        }
    ]

    back = await store.rollback("skill", "notes", 1, actor="user", source="ui")
    assert (back.type, back.status, back.version, back.base) == ("rollback", "effective", 1, 2)
    assert "1. Listen." in live.read_text()
    assert {r.version: r.status for r in store.history("skill", "notes") if r.type == "change"} == {
        1: "effective",
        2: "rolled-back",
    }
    assert await refusal(store.rollback("skill", "notes", 1, actor="user", source="ui")) == "unchanged"
    assert await refusal(store.rollback("skill", "notes", 9, actor="user", source="ui")) == "missing"
    # The next change is version 3: numbering never goes back.
    third = await store.submit("skill", "notes", skill(body="1. Summarize."), "A third way.", **by_agent())
    assert (third.version, third.base) == (3, 1)

    # Another store over the same home reads the same state.
    store.close()
    again = Evolve(tmp_path / "evolve", Config())
    assert again.listing()[0]["effective"] == 3 and len(again.history("skill", "notes")) == 4
    assert (await again.checkout("skill", "notes"))[1] == 3


@pytest.mark.parametrize(
    ("files", "why"),
    [
        ({"README.md": File(b"x")}, "SKILL.md is missing"),
        (skill(name="other"), 'frontmatter name must be "notes"'),
        (skill(description=SKILL_TEMPLATE_DESCRIPTION), "still the template text"),
        (skill(description="x" * 1025), "exceeds 1024 characters"),
        (skill(description="Notes: the short kind."), "frontmatter is not YAML"),
        ({"SKILL.md": File(b"# no frontmatter\n")}, 'frontmatter name must be "notes"'),
    ],
)
async def test_a_skill_that_fails_the_format_check_changes_nothing(store: Evolve, files, why):
    record = await store.submit("skill", "notes", files, "Try.", **by_agent())
    assert record.status == "rejected" and record.version is None and why in record.gate[0].detail
    assert not (store.skills.root / "notes").exists() and store.listing()[0]["effective"] is None


async def test_arguments_that_do_not_hold_are_refused(store: Evolve):
    for kind, object_id, reason in [
        ("page", "notes", "r"),
        ("skill", "Notes", "r"),
        ("skill", "a--b", "r"),
        ("skill", "notes", " "),
    ]:
        submitted = store.submit(kind, object_id, skill(), reason, **by_agent())  # ty: ignore[invalid-argument-type]
        assert await refusal(submitted) == "invalid"
    assert store.listing() == []


async def test_approval_holds_a_change_until_the_user_decides(tmp_path: Path):
    store = Evolve(tmp_path / "evolve", Config(skill_approval=True))
    waiting = await store.submit("skill", "notes", skill(), "New.", **by_agent())
    assert waiting.status == "pending" and waiting.gate[-1].model_dump(exclude_none=True) == {
        "check": "approval",
        "outcome": "waiting",
    }
    assert not (store.skills.root / "notes").exists()
    assert [r.id for r in store.pending()] == [waiting.id] and store.listing()[0]["pending"] == 1
    # The user's own action does not wait.
    mine = await store.submit("skill", "mine", skill("mine"), "Mine.", actor="user", source="ui")
    assert mine.status == "effective"

    approved = await store.approve(waiting.id)
    assert approved.status == "effective" and approved.version == 1 and approved.gate[-1].outcome == "passed"
    assert (store.skills.root / "notes" / "SKILL.md").exists()
    assert await refusal(store.approve(waiting.id)) == "state"

    declined = await store.submit("skill", "notes", skill(body="1. Other."), "Change.", **by_agent())
    rejected = await store.reject(declined.id, "  Keep it as it is. ")
    assert (rejected.status, rejected.error, rejected.gate[-1].outcome) == ("rejected", "Keep it as it is.", "failed")
    assert "1. Listen." in (store.skills.root / "notes" / "SKILL.md").read_text()
    # The agent's rollback waits as well; the user's applies at once.
    await store.submit("skill", "notes", skill(body="1. Third."), "Mine.", actor="user", source="ui")
    proposed = await store.rollback("skill", "notes", 1, reason="It was better.", **by_agent())
    assert proposed.status == "pending" and store.listing()[1]["effective"] == 2
    assert (await store.approve(proposed.id)).status == "effective" and store.listing()[1]["effective"] == 1


async def test_pause_release_and_delete(store: Evolve, tmp_path: Path):
    await store.submit("skill", "notes", skill(), "New.", **by_agent())
    store.set_paused("skill", "notes", True)
    assert await refusal(store.submit("skill", "notes", skill(body="x"), "Change.", **by_agent())) == "paused"
    store.set_paused("skill", "notes", False)

    await store.remove("skill", "notes", "release")
    assert store.listing() == [] and not (store.skills.root / "notes").exists()
    assert "1. Listen." in (tmp_path / "user" / "notes" / "SKILL.md").read_text()
    assert await refusal(store.checkout("skill", "notes")) == "missing"
    # A removed object comes back with its history; its numbering continues.
    back = await store.submit("skill", "notes", skill(body="1. Back."), "Back.", **by_agent())
    assert (back.version, back.base) == (2, None)
    assert await refusal(store.remove("skill", "notes", "release")) == "occupied"
    await store.remove("skill", "notes", "delete")
    assert store.listing() == [] and not (store.skills.root / "notes").exists()


async def test_a_hand_edit_of_a_live_skill_is_recorded(store: Evolve):
    await store.submit("skill", "notes", skill(), "New.", **by_agent())
    live = store.skills.root / "notes" / "SKILL.md"
    live.write_text(live.read_text().replace("1. Listen.", "1. Listen closely."))
    (written,) = await store.reconcile()
    assert (written.actor, written.source, written.status, written.version, written.base) == (
        "user",
        "manual",
        "effective",
        2,
        1,
    )
    assert await store.reconcile() == []
    # An edit that breaks the format is left alone and recorded once it holds again.
    live.write_text("broken")
    assert await store.reconcile() == [] and store.listing()[0]["effective"] == 2
    live.write_text(skill(body="1. Fixed.")["SKILL.md"].content.decode())
    assert [r.version for r in await store.reconcile()] == [3]
    # A submission is made against the hand edit, not against the version before it.
    files, version = await store.checkout("skill", "notes") or ({}, None)
    assert version == 3 and b"Fixed" in files["SKILL.md"].content


# ---------------------------------------------------------------------- plugins
def test_the_plugin_format_check_and_the_forced_approval():
    def check(files, **options):
        return format_check("plugin", "clock", files, **options)

    assert check(plugin()).outcome == "passed"
    assert check(plugin_template("clock", "basic")).outcome == "passed"
    for files, why in [
        ({"x.py": File(b"")}, "pyproject.toml is missing"),
        (plugin(name="pyh-other"), 'project.name must be "pyh-clock"'),
        (plugin(version="one"), "not a static PEP 440 version"),
        (
            {
                **plugin(),
                "pyproject.toml": File(plugin()["pyproject.toml"].content.replace(b"clock = ", b"# clock = ")),
            },
            "has no entry",
        ),
        (
            {
                **plugin(),
                "pyproject.toml": File(plugin()["pyproject.toml"].content.replace(b"core>=0.1.0,<0.2.0", b"api")),
            },
            "must name pyxis-harness-core",
        ),
        (
            {**plugin(), "pyproject.toml": File(plugin()["pyproject.toml"].content.replace(b">=0.1.0,<0.2.0", b">=9"))},
            "does not admit this harness",
        ),
    ]:
        found = check(files)
        assert found.outcome == "failed" and why in found.detail, (why, found.detail)
    assert "greater than 0.2.0" in check(plugin("0.2.0"), floor="0.2.0").detail
    assert check(plugin("0.2.1"), floor="0.2.0").outcome == "passed"
    assert check(plugin(name="kept-name"), name="kept-name").outcome == "passed"

    drafted = format_check("skill", "notes", skill_template("notes", "Notes"))
    assert drafted.outcome == "failed" and "still the template text" in drafted.detail
    template = plugin_template("clock", "basic")
    assert not runs_build_code(template) and third_party(template) == set()
    assert runs_build_code({**plugin(), "setup.py": File(b"")})
    assert runs_build_code(plugin(tail="\n[tool.hatch.build.hooks.custom]\npath = 'x.py'\n"))
    assert runs_build_code(
        {"pyproject.toml": File(plugin()["pyproject.toml"].content.replace(b"hatchling.build", b"mine"))}
    )
    assert third_party(plugin(deps=("Requests==2.0", "pyxis-harness-http==0.1"))) == {"requests"}

    off, on = Config(plugin_approval=False), Config()
    assert needs_approval(on, "plugin", "agent", plugin(), None) and not needs_approval(
        on, "plugin", "user", plugin(), None
    )
    assert not needs_approval(off, "plugin", "agent", plugin(), None)
    assert needs_approval(off, "plugin", "agent", plugin(deps=("requests==2.0",)), plugin())
    assert not needs_approval(off, "plugin", "agent", plugin(deps=("requests==2.0",)), plugin(deps=("requests==1.0",)))
    assert needs_approval(off, "plugin", "agent", {**plugin(), "setup.py": File(b"")}, plugin())
    assert not needs_approval(on, "skill", "agent", skill(), None)


async def test_a_plugin_change_is_installed_after_approval(store: Evolve, host: Host):
    waiting = await store.submit("plugin", "clock", plugin(), "The user asked for a clock.", **by_agent())
    assert waiting.status == "pending" and [c.check for c in waiting.gate] == ["format", "checks", "approval"]
    assert waiting.gate[1].outcome == "skipped" and host.calls == []
    first = await store.approve(waiting.id)
    assert (first.status, first.version, first.package_version) == ("effective", 1, "0.1.0")
    assert host.calls == [("install", "pyh-clock", "0.1.0", None)]  # an approval resumes no session
    assert store.listing()[0] | {"signals": None} == {
        "kind": "plugin",
        "id": "clock",
        "title": "clock",
        "effective": 1,
        "previous": None,
        "versions": 1,
        "pending": 0,
        "paused": False,
        "package": "pyh-clock",
        "package_version": "0.1.0",
        "restart": True,
        "signals": None,
    }
    # A later version carries a greater number; the same one is refused by the format check.
    same = await store.submit("plugin", "clock", {**plugin(), "x.txt": File(b"x")}, "Again.", actor="user", source="ui")
    assert same.status == "rejected" and "greater than 0.1.0" in same.gate[0].detail

    host.refuse = "rejected at preflight\nclock: ImportError"
    broken = await store.submit("plugin", "clock", plugin("0.2.0"), "Fix.", actor="user", source="ui")
    assert (broken.status, broken.error, broken.version) == ("failed", host.refuse, None)
    assert store.listing()[0]["effective"] == 1
    host.refuse = None
    second = await store.submit("plugin", "clock", plugin("0.3.0"), "Fix.", actor="user", source="ui")
    assert (second.status, second.version) == ("effective", 2) and host.dists == {"pyh-clock": "0.3.0"}

    back = await store.rollback("plugin", "clock", 1, actor="user", source="ui")
    assert back.status == "effective" and host.calls[-1] == ("install", "pyh-clock", "0.1.0", None)
    # After a rollback the number still rises above every recorded one.
    low = await store.submit("plugin", "clock", plugin("0.2.5"), "Low.", actor="user", source="ui")
    assert low.status == "rejected" and "greater than 0.3.0" in low.gate[0].detail

    await store.remove("plugin", "clock", "delete")
    assert host.calls[-1] == ("remove", "pyh-clock") and store.listing() == []


async def test_source_checks_reject_and_an_outside_removal_is_noticed(tmp_path: Path, host: Host):
    seen = []

    async def checks(files):
        seen.append(sorted(files))
        outcome = "failed" if "bad.py" in files else "passed"
        return {"check": "checks", "outcome": outcome, **({"detail": "lint: F401"} if outcome == "failed" else {})}

    async def typed(files):
        return Check(**await checks(files))

    store = Evolve(tmp_path / "evolve", Config(plugin_approval=False), host=host, checks=typed)
    bad = await store.submit("plugin", "clock", {**plugin(), "bad.py": File(b"import os\n")}, "New.", **by_agent())
    assert bad.status == "rejected" and bad.gate[-1].detail == "lint: F401" and host.calls == []
    good = await store.submit("plugin", "clock", plugin(), "New.", **by_agent())
    assert good.status == "effective" and [c.outcome for c in good.gate] == ["passed", "passed"]
    assert host.calls == [("install", "pyh-clock", "0.1.0", "s1")]  # in effect within the run: its session resumes
    # A new third-party dependency waits for the user even with the approval switched off.
    grown = await store.submit("plugin", "clock", plugin("0.2.0", deps=("requests==2.0",)), "Fetch.", **by_agent())
    assert grown.status == "pending"

    host.dists.clear()  # uninstalled by another path
    assert await store.reconcile() == [] and store.listing() == []
    assert store.record(grown.id).status == "rejected"


# ---------------------------------------------------------------------- directories
def test_a_directory_is_read_and_written_as_a_content(tmp_path: Path):
    source = tmp_path / "work"
    write_directory(source, {"a.txt": File(b"a"), "bin/run": File(b"#!/bin/sh\n", True), "deep/er/x.md": File(b"x")})
    for junk in ("__pycache__/a.pyc", ".git/HEAD", "node_modules/x/index.js", "pkg.egg-info/PKG-INFO", ".DS_Store"):
        (source / junk).parent.mkdir(parents=True, exist_ok=True)
        (source / junk).write_bytes(b"junk")
    files = read_directory(source)
    assert sorted(files) == ["a.txt", "bin/run", "deep/er/x.md"] and files["bin/run"].executable
    (source / "link").symlink_to(source / "a.txt")
    with pytest.raises(EvolveError, match="symbolic link: link"):
        read_directory(source)
    (tmp_path / "empty").mkdir()
    for path, code in [(tmp_path / "empty", "content"), (tmp_path / "absent", "missing")]:
        with pytest.raises(EvolveError) as caught:
            read_directory(path)
        assert caught.value.code == code


def test_adoptable_skills_are_the_user_s_own_that_qualify(tmp_path: Path):
    for name, files in [
        ("notes", skill()),
        ("managed", skill("managed")),
        ("misnamed", skill("x")),
        ("Upper", skill("Upper")),
    ]:
        write_directory(tmp_path / name, files)
    (tmp_path / "plain.md").write_text("x")
    assert adoptable(tmp_path, {"managed"}) == [{"id": "notes", "description": "Take meeting notes."}]
    assert adoptable(tmp_path / "absent", set()) == [] and adoptable(None, set()) == []


# ---------------------------------------------------------------------- signals
def test_signals_mark_an_object_and_compare_versions(tmp_path: Path):
    clock = [datetime(2026, 1, 1, tzinfo=UTC)]

    def now() -> datetime:
        clock[0] += timedelta(minutes=1)
        return clock[0]

    log = SignalLog(tmp_path, now)

    def run(version: int, name: str, *, stopped: bool = False, failed: bool = False) -> None:
        log.use("plugin", "clock", version, "s", name)
        log.use("plugin", "clock", version, "s", name)  # once per object and run
        if failed:
            log.signal("plugin", "clock", version, "tool-failure", detail="  boom \n again ", session="s", run=name)
        log.run_ended("s", name, stopped)

    for i in range(5):
        run(1, f"a{i}", stopped=i == 0)
    assert log.summary("plugin", "clock", 1) == {
        "version": 1,
        "uses": 5,
        "stopped": 1,
        "strong": 0,
        "recent_strong": 0,
        "needs_improvement": False,
    }
    for i in range(5):
        run(2, f"b{i}", failed=i < 3)
    summary = log.summary("plugin", "clock", 2, 1)
    assert (summary["uses"], summary["strong"], summary["needs_improvement"]) == (5, 3, True)
    assert summary["observation"] == {"previous": 1, "uses": 5, "signals": 3, "previous_signals": 1, "worse": True}
    assert log.signals("plugin", "clock")[0] | {"time": ""} == {
        "kind": "plugin",
        "id": "clock",
        "version": 2,
        "type": "tool-failure",
        "time": "",
        "session": "s",
        "run": "b2",
        "detail": "boom again",
    }
    # Strong signals older than the ten latest uses no longer mark the object.
    for i in range(11):
        run(2, f"c{i}")
    later = log.summary("plugin", "clock", 2, 1)
    assert (later["uses"], later["strong"], later["recent_strong"], later["needs_improvement"]) == (16, 3, 0, False)
    assert log.summary("skill", "notes", 1)["uses"] == 0 and log.signals("skill", "notes") == []


def test_the_feed_reads_uses_failures_and_stops_from_the_harness_s_events(tmp_path: Path):
    log = SignalLog(tmp_path)
    on = [True]
    feed = SignalFeed(
        log,
        enabled=lambda: on[0],
        effective=lambda kind, name: {"skill/notes": 2, "plugin/clock": 1}.get(f"{kind}/{name}"),
        skills_mount=lambda: "/skills/evolve/",
        plugin_of={"clock-entry": "clock"}.get,
    )

    def call(name, owner=None, **args):
        return SimpleNamespace(name=name, owner=owner, args=args, session_id="s")

    ok, failed = SimpleNamespace(status="success", content="12:00"), SimpleNamespace(status="error", content="no zone")
    feed.tool_result(call("read_file", file_path="/skills/evolve/notes/SKILL.md"), ok)  # no run yet
    feed.turn_started(SimpleNamespace(session_id="s", run_id="r1"))
    assert feed.run_of("s") == "r1"
    for seen in [
        call("read_file", file_path="/skills/evolve/notes/SKILL.md"),
        call("read_file", file_path="/skills/evolve/notes/extra.md"),
        call("read_file", file_path="/skills/user/notes/SKILL.md"),
        call("read_file", file_path="/skills/evolve/unmanaged/SKILL.md"),
        call("shout", owner="other-entry"),
    ]:
        feed.tool_result(seen, ok)
    feed.tool_result(call("now", owner="clock-entry"), failed)
    feed.turn_ended(SimpleNamespace(session_id="s", run_id="r1", outcome="cancelled"))
    assert [(u["kind"], u["id"], u["version"], u["run"], u["stopped"]) for u in log.uses()] == [
        ("skill", "notes", 2, "r1", True),
        ("plugin", "clock", 1, "r1", True),
    ]
    assert [(s["type"], s["detail"]) for s in log.signals("plugin", "clock")] == [("tool-failure", "now: no zone")]
    # Switched off, nothing is recorded.
    on[0] = False
    feed.turn_started(SimpleNamespace(session_id="s", run_id="r2"))
    feed.tool_result(call("now", owner="clock-entry"), failed)
    feed.turn_ended(SimpleNamespace(session_id="s", run_id="r2", outcome="completed"))
    assert len(log.uses()) == 2 and len(log.signals("plugin", "clock")) == 1


# ---------------------------------------------------------------------- the harness
def patch(replies):
    return [
        {"id": "scripted", "name": "testkit.scripted", "after": "llm", "config": {"replies": replies}},
        {"id": "llm", "config": {"default": "scripted:test"}},
        {"id": "http", "config": {"serve": False}},
    ]


def client(h, **headers):
    transport = httpx.ASGITransport(app=h.get("http").app)
    return httpx.AsyncClient(transport=transport, base_url=ORIGIN, timeout=60, headers=headers)


def called(name: str, **args):
    return {"content": "", "tool_calls": [{"name": name, "args": args, "id": f"c-{name}-{len(args)}"}]}


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


async def test_the_agent_writes_a_skill_and_the_page_shows_and_changes_it(home):
    scripted.CALLS.clear()
    profile = Profile.init("web", home=str(home))
    draft = {"kind": "skill", "id": "notes", "directory": "/drafts/notes"}
    replies = [
        called("evolve_checkout", **draft, title="Notes"),
        called("read_file", file_path="/drafts/notes/SKILL.md"),
        called(
            "edit_file",
            file_path="/drafts/notes/SKILL.md",
            old_string=SKILL_TEMPLATE_DESCRIPTION,
            new_string="Take meeting notes.",
        ),
        called("evolve_submit", **draft, reason="The user asked for a notes skill."),
        called("read_file", file_path="/skills/evolve/notes/SKILL.md"),
        called("evolve_list"),
        {"content": "The skill is in effect."},
        {"content": "Listed."},
    ]
    async with Harness(profile, patch=patch(replies)) as h, client(h) as c:
        session = (await c.post("/api/sessions", json={})).json()["id"]
        seen = events((await c.post(f"/api/sessions/{session}/messages", json={"content": "Make a notes skill."})).text)
        results = {e["name"]: e["content"] for e in seen if e["type"] == "tool_result"}
        checkout, submitted, listed = (
            json.loads(results[n]) for n in ("evolve_checkout", "evolve_submit", "evolve_list")
        )
        assert checkout == {
            "ok": True,
            "directory": "/drafts/notes",
            "created": True,
            "version": None,
            "files": ["SKILL.md"],
        }
        assert (submitted["ok"], submitted["status"], submitted["version"]) == (True, "effective", 1)
        assert submitted["working_copy"] == "removed" and submitted["next"] == "The change is in effect."
        assert listed["gate"] == {"skill_approval": False, "plugin_approval": True}
        assert listed["objects"][0]["signals"] == {"uses": 1, "stopped": 0, "strong": 0, "needs_improvement": False}
        workspace = Path((await h.get("agents").get_session(session))["workspace"] or h.get("workspace").root)
        assert not (workspace / "drafts" / "notes").exists()
        evolve = h.get("evolve")
        assert "Take meeting notes." in (evolve.store.skills.root / "notes" / "SKILL.md").read_text()

        # The thread listed its skills before this one existed; its next run lists them again.
        system = [c["messages"][0][1] for c in scripted.CALLS if "messages" in c]
        assert "Managed skills and plugins" in system[0] and "Take meeting notes." not in system[0]
        await c.post(f"/api/sessions/{session}/messages", json={"content": "Which skills are there?"})
        system = [c["messages"][0][1] for c in scripted.CALLS if "messages" in c]
        assert "Take meeting notes." in system[-1] and "/skills/evolve/notes/SKILL.md" in system[-1]

        state = (await c.get("/api/evolve/state")).json()
        assert state["settings"] == {"skill_approval": False, "plugin_approval": True, "signals": True}
        assert (state["pending"], state["adoptable"], state["supervised"], state["restart"]) == ([], [], False, False)
        (shown,) = state["objects"]
        assert (shown["id"], shown["title"], shown["effective"], shown["signals"]["uses"]) == ("notes", "Notes", 1, 1)
        (record,) = (await c.get("/api/evolve/objects/skill/notes/records")).json()["records"]
        assert (record["source"], record["actor"], record["reason"]) == (
            f"session:{session}",
            "agent",
            "The user asked for a notes skill.",
        )
        assert record["run"] and (await c.get(f"/api/evolve/sessions/{session}/records")).json()["records"] == [record]
        diff = (await c.get(f"/api/evolve/records/{record['id']}/diff")).json()
        assert [(f["path"], f["change"], "before" in f) for f in diff["files"]] == [("SKILL.md", "added", False)]

        # The user notes a problem, pauses the object, and turns the skill approval on.
        noted = await c.post("/api/evolve/objects/skill/notes/problem", json={"text": "It skips the action items."})
        assert noted.json()["objects"][0]["signals"]["strong"] == 1
        assert (await c.get("/api/evolve/objects/skill/notes/signals")).json()["signals"][0]["detail"] == (
            "It skips the action items."
        )
        assert (await c.post("/api/evolve/objects/skill/notes/pause", json={"paused": True})).json()["objects"][0][
            "paused"
        ]
        saved = await c.put("/api/evolve/settings", json={"skill_approval": True})
        assert saved.json() == {"skill_approval": True, "plugin_approval": True, "signals": True}
        stored = yaml.safe_load((profile.dir / "harness.patch.yaml").read_text())
        assert {"id": "evolve", "merge": True, "config": {"skill_approval": True}} in stored

        # A skill of the user's own directory comes under management, and goes back.
        mine = h.get("configCenter").skills.enabled_dir
        write_directory(mine / "review", skill("review", "Review a document."))
        assert (await c.get("/api/evolve/state")).json()["adoptable"] == [
            {"id": "review", "description": "Review a document."}
        ]
        adopted = (await c.post("/api/evolve/adopt", json={"id": "review"})).json()["record"]
        assert (adopted["status"], adopted["actor"], adopted["version"]) == ("effective", "user", 1)
        assert not (mine / "review").exists() and (evolve.store.skills.root / "review" / "SKILL.md").exists()
        assert (await c.post("/api/evolve/adopt", json={"id": "review"})).status_code == 400
        released = await c.post("/api/evolve/objects/skill/review/remove", json={"mode": "release"})
        assert [o["id"] for o in released.json()["objects"]] == ["notes"] and (mine / "review" / "SKILL.md").exists()

        # Refusals carry the code; another origin is not answered.
        gone = await c.post("/api/evolve/objects/skill/review/rollback", json={"version": 1})
        assert (gone.status_code, gone.json()["detail"]) == (404, "missing: skill/review")
        assert (await c.post(f"/api/evolve/records/{record['id']}/approve")).status_code == 409
        assert (await c.get("/api/evolve/objects/page/notes/records")).status_code == 422
        async with client(h, origin="http://evil.example") as other:
            assert (await other.get("/api/evolve/state")).status_code == 403
            assert (await other.post(f"/api/evolve/records/{record['id']}/approve")).status_code == 403

    # The next generation reads the same ledger and the stored setting.
    async with Harness(profile, patch=patch([]), generation=2) as h2, client(h2) as c2:
        state = (await c2.get("/api/evolve/state")).json()
        assert state["settings"]["skill_approval"] is True
        assert [(o["id"], o["effective"], o["paused"]) for o in state["objects"]] == [("notes", 1, True)]
