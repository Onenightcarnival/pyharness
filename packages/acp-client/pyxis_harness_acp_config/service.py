from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, ClassVar

import yaml
from pydantic import ValidationError

from pyxis_harness import Service, manage
from pyxis_harness.config import ConfigError, interpolate
from pyxis_harness_mcp_servers import references

from . import skills
from .config import Config, Delivery
from .delivery import HARNESS_SKILLS, acp_servers, chosen_model, enabled_servers, harness_patch, model_env, selected
from .routes import build_router

PATCH = "delivered.patch.yaml"  # in an engine's data directory: the patch a `pyh acp` run is given
SKILLS = "skills"  # beside the workspaces: the skills of a harness without the config center


class AcpConfigService(Service):
    """
    The model routes of the registry, MCP servers and skills, given to each engine in the engine's own way.

    | what         | a `pyh acp` engine (`harness`)                | any other ACP agent                      |
    |--------------|-----------------------------------------------|------------------------------------------|
    | model routes | a patch of its profile's routes; keys by      | environment variables of `model_env`,    |
    |              | environment                                   | for the model it starts with             |
    | MCP servers  | the same patch                                | `mcpServers` of `session/new` and `load` |
    | skills       | copied into its user skills                   | copied into `skills_dir`                 |
    | when         | the engine's process starts                   | its process starts; each session for MCP |

    The model of one session is not given here: the session service sets it as the agent's `model` option.

    A change reaches an engine at its next start: ``fingerprint()`` names the configuration as it is now,
    ``delivered`` keeps what each engine was last given and under which fingerprint.
    """

    key = "acpConfig"
    name = "pyxis-harness-acp-config"
    inject: ClassVar[list[str]] = ["http", "webui"]
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self.delivered: dict[str, dict[str, Any]] = {}

    async def start(self) -> None:
        self.ctx.http.include_router(build_router(self), prefix="/api/acp-config", tags=[self.name])
        self.ctx.webui.register_client(Path(__file__).with_name("client.js"))

    # ------------------------------------------------------------------ where things are
    def _profile(self) -> Any:
        return self.ctx.get("profile", None)

    def _registry(self) -> Any:
        """The model registry (`ctx.llm`), when this harness has one."""
        registry = self.ctx.get("llm", None)
        return registry if hasattr(registry, "describe_route") else None

    def _servers(self) -> Any:
        """The registry of MCP servers (`ctx.mcp`), when this harness has one."""
        servers = self.ctx.get("mcp", None)
        return servers if hasattr(getattr(servers, "config", None), "servers") else None

    def _lookup(self, reference: str) -> str | None:
        """The value of a credential reference: the profile's store, the environment first."""
        profile = self._profile()
        return profile.credentials.get(reference) if profile is not None else None

    def fingerprint(self) -> str:
        """
        What engines are given, as it is now: what each engine takes, the registry's routes and which of their
        keys are set, the MCP servers and which of their credentials are set, the names of the skills.
        """
        registry, servers = self._registry(), self._servers()
        routes: Any = None
        if registry is not None:
            keys = {name: bool(registry.api_key_for(name)[0]) for name in registry.config.providers}
            routes = [registry.config.model_dump(mode="json"), keys]
        mcp: Any = None
        if servers is not None:
            listed = servers.config.servers
            held = sorted({ref for cfg in listed.values() for ref in references(cfg) if self._lookup(ref)})
            mcp = [{name: cfg.model_dump(mode="json") for name, cfg in listed.items()}, held]
        names = [skill["name"] for skill in skills.listing(self.skills_root())]
        whole = json.dumps([self.config.model_dump(mode="json"), routes, mcp, names], sort_keys=True)
        return hashlib.sha256(whole.encode()).hexdigest()[:16]

    def skills_root(self) -> Path:
        """The enabled skills: the config center's (`ctx.configCenter`), else `skills` beside the workspaces."""
        store = getattr(self.ctx.get("configCenter", None), "skills", None)
        if store is not None:
            return Path(store.enabled_dir)
        documents = getattr(self._profile(), "documents", None)
        return (Path(documents) if documents is not None else Path.cwd()) / SKILLS

    def delivery(self, engine: str) -> Delivery:
        return self.config.engines.get(engine) or Delivery()

    # ------------------------------------------------------------------ delivery
    def launch(self, engine: str, *, harness: bool, args: list[str], home: Path) -> dict[str, Any]:
        """
        What an engine's process is started with besides its own command: ``{"args", "env"}``. Its skills are
        written on the way. ``home``: the engine's data directory; ``args``: the engine's own arguments.
        """
        delivery, registry = self.delivery(engine), self._registry()
        names = selected(delivery.skills, [skill["name"] for skill in skills.listing(self.skills_root())])
        chosen = chosen_model(registry, delivery)
        report: dict[str, Any] = {
            "fingerprint": self.fingerprint(),
            "at": time.time(),
            "adapter": "harness" if harness else "env",
            "model": f"{chosen[0]}:{chosen[1]}" if chosen else None,
        }
        extra: dict[str, Any] = {"args": [], "env": {}}
        if harness:
            ops, extra["env"] = harness_patch(delivery, registry, self._servers(), self._lookup)
            if ops:
                home.mkdir(parents=True, exist_ok=True)
                (home / PATCH).write_text(yaml.safe_dump(ops, allow_unicode=True, sort_keys=False), encoding="utf-8")
                extra["args"] = ["--patch", str(home / PATCH)]
            target = self._harness_skills(args)
            report["patch"] = [op["id"] for op in ops]
        else:
            extra["env"] = model_env(delivery, registry) if registry is not None else {}
            target = Path(delivery.skills_dir).expanduser() if delivery.skills_dir else None
            report["env"] = sorted(extra["env"])
        report["skills"] = skills.sync(self.skills_root(), names, target) if target is not None else None
        self.delivered[engine] = report
        return extra

    @staticmethod
    def _harness_skills(args: list[str]) -> Path | None:
        """The user skills of a `pyh acp` run: under the data directory its ``--data`` names."""
        if "--data" not in args[:-1]:
            return None
        return Path(args[args.index("--data") + 1]).expanduser().joinpath(*HARNESS_SKILLS)

    def is_current(self, engine: str) -> bool:
        """Whether the engine, as it was last started, has what it would be given now."""
        given = self.delivered.get(engine)
        return given is None or given["fingerprint"] == self.fingerprint()

    def session_servers(self, engine: str, *, harness: bool, http: bool, sse: bool) -> list[Any]:
        """The MCP servers a session of the engine is opened with; a `pyh acp` engine has them by its patch."""
        if harness:
            return []
        registry = self._servers()
        home = registry.home() if registry is not None else None
        given, left = acp_servers(self.delivery(engine), registry, self._lookup, http=http, sse=sse, home=home)
        if engine in self.delivered:
            self.delivered[engine]["mcp"] = [server.name for server in given]
            self.delivered[engine]["mcp_left"] = left
        return given

    # ------------------------------------------------------------------ the page's view
    def describe(self) -> dict[str, Any]:
        profile = self._profile()
        registry = self._registry()
        listed: dict[str, Any] = registry.directory() if registry is not None else {"default": None, "groups": []}
        root = self.skills_root()
        agents = self.ctx.get("agents", None)
        now = self.fingerprint()
        engines = []
        for engine in agents.describe_engines() if hasattr(agents, "describe_engines") else []:
            given = self.delivered.get(engine["id"])
            engines.append(
                {
                    **engine,
                    "delivery": self.delivery(engine["id"]).model_dump(),
                    "delivered": given,
                    "current": given is not None and given["fingerprint"] == now,
                }
            )
        return {
            "fingerprint": now,
            "editable": profile is not None,
            "models": {
                "default": listed["default"],
                "specs": [model["spec"] for group in listed["groups"] for model in group["models"]],
            },
            "mcp": sorted(enabled_servers(self._servers(), Delivery())),
            "skills": {"directory": str(root), "items": skills.listing(root)},
            "engines": engines,
        }

    # ------------------------------------------------------------------ changes
    async def _replace(self, **fields: Any) -> None:
        """Take a changed configuration: validated whole, written to the profile patch."""
        try:
            config = Config.model_validate({**self.config.model_dump(), **fields})
        except ValidationError as exc:
            raise ValueError("; ".join(error["msg"] for error in exc.errors())) from None
        data = config.model_dump(mode="json", exclude_defaults=True)
        profile = self._profile()
        if profile is not None:
            # The profile patch reads `${name}` as a variable of the harness: one it does not know breaks the entry.
            try:
                interpolate(data, profile.variables())
            except ConfigError as exc:
                raise ValueError(f"{exc}; `${{...}}` is the harness's own variable syntax") from None
        self.config = config
        if profile is not None:
            await manage.set_entry_config(profile, self.ctx.entry_id, data, merge=False, preflight=False)

    async def set_delivery(self, engine: str, delivery: dict[str, Any]) -> None:
        engines = {**self.config.model_dump()["engines"], engine: Delivery.model_validate(delivery).model_dump()}
        await self._replace(engines=engines)

    async def forget_engine(self, engine: str) -> None:
        self.delivered.pop(engine, None)
        if engine in self.config.engines:
            engines = {key: value for key, value in self.config.model_dump()["engines"].items() if key != engine}
            await self._replace(engines=engines)
