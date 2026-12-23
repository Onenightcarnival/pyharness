from __future__ import annotations

import time
from pathlib import Path
from typing import Any, ClassVar

import yaml
from pydantic import ValidationError

from pyxis_harness import Service, manage
from pyxis_harness.config import ConfigError, interpolate

from . import skills
from .config import PROTOCOLS, Config, Delivery, McpServer, ModelService
from .delivery import HARNESS_SKILLS, acp_servers, harness_patch, key_reference, model_env, selected
from .routes import build_router

PATCH = "delivered.patch.yaml"  # in an engine's data directory: the patch a `pyh acp` run is given
SKILLS = "skills"  # beside the workspaces: the skills, unless `skills_dir` names another directory


class AcpConfigService(Service):
    """
    Model services, MCP servers and skills, defined once and given to each engine in the engine's own way.

    | what           | a `pyh acp` engine (`harness`)              | any other ACP agent                      |
    |----------------|---------------------------------------------|------------------------------------------|
    | model services | a patch of its profile's routes; keys by    | environment variables of `model_env`     |
    |                | environment                                 |                                          |
    | MCP servers    | the same patch                              | `mcpServers` of `session/new` and `load` |
    | skills         | copied into its user skills                 | copied into `skills_dir`                 |
    | when           | the engine's process starts                 | its process starts; each session for MCP |

    A change reaches an engine at its next start: ``revision`` counts changes, ``delivered`` keeps what each
    engine was last given and at which revision.
    """

    key = "acpConfig"
    name = "pyxis-harness-acp-config"
    inject: ClassVar[list[str]] = ["http", "webui"]
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self.revision = 1
        self.delivered: dict[str, dict[str, Any]] = {}

    async def start(self) -> None:
        self.ctx.http.include_router(build_router(self), prefix="/api/acp-config", tags=[self.name])
        self.ctx.webui.register_client(Path(__file__).with_name("client.js"))

    # ------------------------------------------------------------------ where things are
    def _profile(self) -> Any:
        return self.ctx.get("profile", None)

    def keys(self) -> dict[str, str]:
        """The keys of the model services that have one, by service."""
        profile = self._profile()
        if profile is None:
            return {}
        store = profile.credentials
        found = {name: store.get(key_reference(name)) for name in self.config.models}
        return {name: key for name, key in found.items() if key}

    def skills_root(self) -> Path:
        if self.config.skills_dir:
            return Path(self.config.skills_dir).expanduser()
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
        delivery, keys = self.delivery(engine), self.keys()
        names = selected(delivery.skills, [skill["name"] for skill in skills.listing(self.skills_root())])
        report: dict[str, Any] = {
            "revision": self.revision,
            "at": time.time(),
            "adapter": "harness" if harness else "env",
        }
        extra: dict[str, Any] = {"args": [], "env": {}}
        if harness:
            ops = harness_patch(self.config, delivery)
            if ops:
                home.mkdir(parents=True, exist_ok=True)
                (home / PATCH).write_text(yaml.safe_dump(ops, allow_unicode=True, sort_keys=False), encoding="utf-8")
                extra["args"] = ["--patch", str(home / PATCH)]
            extra["env"] = {key_reference(name): key for name, key in keys.items()}
            target = self._harness_skills(args)
            report["patch"] = [op["id"] for op in ops]
        else:
            extra["env"] = model_env(self.config, delivery, keys)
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

    def session_servers(self, engine: str, *, harness: bool, http: bool, sse: bool) -> list[Any]:
        """The MCP servers a session of the engine is opened with; a `pyh acp` engine has them by its patch."""
        if harness:
            return []
        servers = acp_servers(self.config, self.delivery(engine), http=http, sse=sse)
        if engine in self.delivered:
            self.delivered[engine]["mcp"] = [server.name for server in servers]
        return servers

    # ------------------------------------------------------------------ the page's view
    def describe(self) -> dict[str, Any]:
        profile = self._profile()
        store = profile.credentials if profile is not None else None
        models = {}
        for name, service in self.config.models.items():
            key = store.describe(key_reference(name)) if store is not None else {"configured": False}
            models[name] = {**service.model_dump(), "key": {"configured": bool(key.get("configured"))}}
        root = self.skills_root()
        agents = self.ctx.get("agents", None)
        engines = []
        for engine in agents.describe_engines() if hasattr(agents, "describe_engines") else []:
            given = self.delivered.get(engine["id"])
            engines.append(
                {
                    **engine,
                    "delivery": self.delivery(engine["id"]).model_dump(),
                    "delivered": given,
                    "current": given is not None and given["revision"] == self.revision,
                }
            )
        return {
            "revision": self.revision,
            "editable": profile is not None,
            "protocols": [{"id": key, "title": title} for key, title in PROTOCOLS.items()],
            "models": models,
            "mcp": {name: server.model_dump() for name, server in self.config.mcp.items()},
            "skills": {"directory": str(root), "exists": root.is_dir(), "items": skills.listing(root)},
            "engines": engines,
        }

    # ------------------------------------------------------------------ changes
    async def _replace(self, **fields: Any) -> None:
        """Take a changed configuration: validated whole, counted as a revision, written to the profile patch."""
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
        self.revision += 1
        if profile is not None:
            await manage.set_entry_config(profile, self.ctx.entry_id, data, merge=False, preflight=False)

    async def set_model(self, name: str, service: dict[str, Any], api_key: str | None = None) -> None:
        """Add or change a model service. ``api_key``: a key to store; ``""`` removes the stored one."""
        models = {**self.config.model_dump()["models"], name: ModelService.model_validate(service).model_dump()}
        await self._replace(models=models)
        profile = self._profile()
        if profile is not None and api_key is not None:
            if api_key:
                profile.credentials.set(key_reference(name), api_key)
            else:
                profile.credentials.delete(key_reference(name))

    async def remove_model(self, name: str) -> None:
        models = {key: value for key, value in self.config.model_dump()["models"].items() if key != name}
        await self._replace(models=models)
        profile = self._profile()
        if profile is not None:
            profile.credentials.delete(key_reference(name))

    async def set_mcp(self, name: str, server: dict[str, Any]) -> None:
        servers = {**self.config.model_dump()["mcp"], name: McpServer.model_validate(server).model_dump()}
        await self._replace(mcp=servers)

    async def remove_mcp(self, name: str) -> None:
        await self._replace(mcp={key: value for key, value in self.config.model_dump()["mcp"].items() if key != name})

    async def set_skills_dir(self, directory: str | None) -> None:
        await self._replace(skills_dir=(directory or "").strip() or None)

    async def set_delivery(self, engine: str, delivery: dict[str, Any]) -> None:
        engines = {**self.config.model_dump()["engines"], engine: Delivery.model_validate(delivery).model_dump()}
        await self._replace(engines=engines)

    async def forget_engine(self, engine: str) -> None:
        self.delivered.pop(engine, None)
        if engine in self.config.engines:
            engines = {key: value for key, value in self.config.model_dump()["engines"].items() if key != engine}
            await self._replace(engines=engines)
