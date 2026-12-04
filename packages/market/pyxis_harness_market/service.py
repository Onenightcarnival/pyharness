from __future__ import annotations

import asyncio
import os
import time
from importlib import metadata
from pathlib import Path
from typing import Any, ClassVar

import httpx
from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import Version

import pyxis_harness
from pyxis_harness import Service, manage, package_toml
from pyxis_harness_launcher import KERNEL, normalize, read_project

from .cache import WheelCache
from .config import Config, Source
from .index import LIMITS, Index, MarketError, describe_wheel, latest_wheels
from .routes import build_router

ENTRY = "market"  # id of this plugin's entry: where the sources are saved
RELEASE: dict[str, Any] = package_toml(__file__)["release"]
LISTED = (  # of describe_wheel: what a listing carries
    "name",
    "summary",
    "description",
    "homepage",
    "author",
    "license",
    "keywords",
    "requires_python",
    "bundles",
    "requires",
)
DESCRIBED = (*LISTED, "version")  # of describe_wheel: what a kept entry must have


class MarketService(Service):
    """Plugin markets: package indexes whose plugins are listed, compared with the profile and installed from."""

    key = "market"
    name = "pyxis-harness-market"
    inject: ClassVar[list[str]] = []
    Config = Config

    def __init__(self, ctx: Any, config: Config) -> None:
        super().__init__(ctx, config)
        self.transport: Any = None  # httpx transport override (tests)
        self._listings: dict[str, tuple[float, dict[str, Any]]] = {}  # source name -> (read at, listing)
        self._unhashed: dict[str, dict[str, Any]] = {}  # URL of a wheel whose link states no SHA-256 -> describe_wheel
        self._release: tuple[float, dict[str, Any]] | None = None  # (read at, release())
        self.wheels = WheelCache(None, DESCRIBED, LIMITS["CACHE_ENTRIES"])

    async def start(self) -> None:
        profile = self._profile()
        if profile is not None:
            self.wheels = WheelCache(Path(profile.data) / "market" / "wheels.json", DESCRIBED, LIMITS["CACHE_ENTRIES"])
        self.ctx.on("app/ready", self._mount)

    def _mount(self) -> None:
        """With an HTTP server: the routes; with the Web UI: the page."""
        http = self.ctx.get("http", None)
        if http is None or not hasattr(http, "include_router"):
            return
        http.include_router(build_router(self), prefix="/api/market", tags=[self.name])
        webui = self.ctx.get("webui", None)
        if webui is not None and hasattr(webui, "register_client"):
            webui.register_client(Path(__file__).with_name("client.js"))

    # ------------------------------------------------------------------ the profile and the harness
    def _profile(self) -> Any:
        return self.ctx.get("profile", None)

    def harness(self) -> dict[str, str]:
        """Version of each distribution of the harness: those of this process that the profile did not install."""
        profile = self._profile()
        own = set(read_project(profile).packages()) if profile is not None else set()
        versions: dict[str, str] = {}
        for dist in metadata.distributions():
            name = dist.metadata["Name"]
            if name and normalize(name) not in own:
                versions.setdefault(normalize(name), dist.version)
        return versions

    def incompatible(self, requires: list[str]) -> list[str]:
        """The requirements of a plugin on distributions of the harness that its versions do not meet."""
        harness = self.harness()
        out = []
        for raw in requires:
            try:
                req = Requirement(raw)
            except InvalidRequirement:
                continue
            if req.marker is not None and not req.marker.evaluate({"extra": ""}):
                continue
            have = harness.get(normalize(req.name))
            if have is not None and req.specifier and not req.specifier.contains(have, prereleases=True):
                out.append(f"{raw}: the harness has {have}")
        return out

    # ------------------------------------------------------------------ the harness's own releases
    def release_index(self) -> str:
        """The index uv installs the harness from: ``UV_DEFAULT_INDEX``, then ``UV_INDEX_URL``, else PyPI."""
        return os.environ.get("UV_DEFAULT_INDEX") or os.environ.get("UV_INDEX_URL") or RELEASE["INDEX"]

    async def release(self, *, refresh: bool = False) -> dict[str, Any]:
        """
        The running harness and the newest version its index offers; kept for ``TTL`` seconds.

        | key       | value                                                  |
        |-----------|--------------------------------------------------------|
        | `current` | version of this harness                                |
        | `latest`  | the newest version to move up to; ``None``: there is none |
        | `index`   | :meth:`release_index`                                  |
        | `error`   | why the index could not be read                        |
        | `fixed`   | ``harness_updates`` is off: no index is read           |

        A release moves up to releases only; a pre-release to any newer version.
        """
        if not self.config.harness_updates:
            return {"current": pyxis_harness.__version__, "latest": None, "index": None, "fixed": True}
        now = time.monotonic()
        if self._release is not None and not refresh and now - self._release[0] < LIMITS["TTL"]:
            return self._release[1]
        current = Version(pyxis_harness.__version__)
        index = Index("harness", self.release_index(), transport=self.transport)
        found: dict[str, Any] = {"current": str(current), "latest": None, "index": index.url}
        try:
            async with index.client() as client:
                files = await index.files(client, KERNEL)
        except httpx.HTTPError as exc:
            found["error"] = f"{index.url} is not reachable: {type(exc).__name__}: {exc}"
        else:
            newer = [
                v for v, _ in latest_wheels(files) if v > current and (current.is_prerelease or not v.is_prerelease)
            ]
            found["latest"] = str(newer[0]) if newer else None
        self._release = (now, found)
        return found

    async def upgrade(self, version: str | None = None) -> dict[str, Any]:
        """Move the profile to ``version`` of the harness (:func:`manage.upgrade`); default: the newest of the index."""
        profile = self._profile()
        if profile is None:
            raise MarketError("no profile: the harness is not upgraded from here")
        if not self.config.harness_updates:
            raise MarketError("the version of the harness is fixed by what starts it")
        target = version or (await self.release(refresh=True))["latest"]
        if target is None:
            raise MarketError("the harness is at the newest version its index offers")
        result = await manage.upgrade(profile, target)
        self._release = None
        return {**result, "version": target}

    # ------------------------------------------------------------------ sources
    def source(self, name: str) -> Source:
        found = next((source for source in self.config.sources if source.name == name), None)
        if found is None:
            raise MarketError(f"no market source named {name!r}")
        return found

    async def save_sources(self, sources: list[Source]) -> None:
        """Replace the sources; they are saved in the profile patch and take effect at once."""
        names = [source.name for source in sources]
        if len(set(names)) != len(names):
            raise MarketError("two market sources have the same name")
        profile = self._profile()
        if profile is not None:
            saved = {"sources": [source.model_dump() for source in sources]}
            await manage.set_entry_config(profile, ENTRY, saved, merge=True, preflight=False)
        self.config.sources = list(sources)
        self._listings.clear()

    # ------------------------------------------------------------------ listing
    async def listing(self, source: Source, *, refresh: bool = False) -> dict[str, Any]:
        """
        Plugins of one source: ``{"plugins", "problems"}``; kept for ``TTL`` seconds. A wheel is read once: what it
        says about itself is kept by its SHA-256 (:class:`WheelCache`), across generations.

        | project of the index                          | listed |
        |-----------------------------------------------|--------|
        | a distribution of the harness                 | no     |
        | no wheel                                      | no     |
        | newest wheel without a bundle entry point     | no     |
        | newest wheel with one                         | yes    |
        """
        kept = self._listings.get(source.name)
        if kept is not None and not refresh and time.monotonic() - kept[0] < LIMITS["TTL"]:
            return kept[1]
        index = Index(source.name, source.url, transport=self.transport)
        skip = set(self.harness())
        gate = asyncio.Semaphore(LIMITS["CONCURRENCY"])
        async with index.client() as client:

            async def plugin(project: str) -> dict[str, Any] | None:
                if normalize(project) in skip:
                    return None
                async with gate:
                    wheels = latest_wheels(await index.files(client, project))
                    if not wheels:
                        return None
                    version, file = wheels[0]
                    info = self.wheels.get(file.sha256) if file.sha256 else self._unhashed.get(file.url)
                    if info is None:
                        info = describe_wheel(await index.wheel(client, file))
                        if file.sha256:
                            self.wheels.put(file.sha256, info)
                        else:
                            self._unhashed[file.url] = info
                if not info["bundles"]:
                    return None
                listed = {k: info[k] for k in LISTED}
                return {
                    **listed,
                    "version": str(version),
                    "versions": [str(v) for v, _ in wheels],
                    "source": source.name,
                }

            projects = await index.projects(client)
            results = await asyncio.gather(*(plugin(project) for project in projects), return_exceptions=True)
        listing: dict[str, Any] = {"plugins": [], "problems": []}
        for project, result in zip(projects, results, strict=True):
            if isinstance(result, BaseException):
                listing["problems"].append(f"{project}: {type(result).__name__}: {result}")
            elif result is not None:
                listing["plugins"].append(result)
        self.wheels.flush()
        self._listings[source.name] = (time.monotonic(), listing)
        return listing

    async def catalog(self, *, refresh: bool = False) -> dict[str, Any]:
        """
        Every source with its plugins, each compared with the profile.

        | key of a plugin  | value                                                                    |
        |------------------|--------------------------------------------------------------------------|
        | `installed`      | version installed into the profile; ``None`` when it is not              |
        | `installed_from` | index the profile pins it to; ``directory`` for a local bundle           |
        | `update`         | the source has a newer version than the installed one                    |
        | `incompatible`   | :meth:`incompatible`: empty when the plugin installs on this harness     |
        """
        profile = self._profile()
        installed: dict[str, str] = {}
        origins: dict[str, dict[str, Any]] = {}
        if profile is not None:
            installed = {normalize(d.metadata["Name"]): d.version for d in profile.package_distributions()}
            origins = read_project(profile).sources
        sources, plugins = [], []
        for source in self.config.sources:
            described: dict[str, Any] = {**source.model_dump(), "error": None, "problems": [], "plugins": 0}
            try:
                listing = await self.listing(source, refresh=refresh)
            except MarketError as exc:
                described["error"] = str(exc)
            else:
                described.update(problems=listing["problems"], plugins=len(listing["plugins"]))
                for plugin in listing["plugins"]:
                    key = normalize(plugin["name"])
                    have, origin = installed.get(key), origins.get(key, {})
                    plugins.append(
                        {
                            **plugin,
                            "installed": have,
                            "installed_from": (origin.get("index") or ("directory" if "path" in origin else None))
                            if have
                            else None,
                            "update": have is not None and Version(plugin["version"]) > Version(have),
                            "incompatible": self.incompatible(plugin["requires"]),
                        }
                    )
            sources.append(described)
        return {"sources": sources, "plugins": sorted(plugins, key=lambda p: (normalize(p["name"]), p["source"]))}

    async def find(self, name: str) -> dict[str, Any] | None:
        """The plugin ``name`` of the first source that lists it, with the source's ``url``; ``None`` when none does."""
        for source in self.config.sources:
            try:
                listing = await self.listing(source)
            except MarketError:
                continue
            for plugin in listing["plugins"]:
                if normalize(plugin["name"]) == normalize(name):
                    return {**plugin, "url": source.url}
        return None

    # ------------------------------------------------------------------ install
    async def install(self, source: str, name: str, version: str | None = None) -> dict[str, Any]:
        """
        Install or update a plugin from a source: :func:`manage.install_package`, the package pinned to that index
        and to one version (default: the newest the source lists).

        The result's ``application`` is the transaction's (``saved``, ``rejected``); the caller schedules the restart.
        """
        profile = self._profile()
        if profile is None:
            raise MarketError("no profile: nothing is installed in this harness")
        found = self.source(source)
        if version is None:
            listed = (await self.listing(found))["plugins"]
            plugin = next((p for p in listed if normalize(p["name"]) == normalize(name)), None)
            if plugin is None:
                raise MarketError(f"the market source {source!r} lists no plugin named {name!r}")
            version = plugin["version"]
        return await manage.install_package(
            profile,
            f"{name}=={version}",
            index_url=found.url,
            index_name=found.name,
            baseline=self.ctx.loader.snapshot(),
        )
