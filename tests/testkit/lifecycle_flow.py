"""Supervisor test driver: restart into a broken configuration, package or harness, then rollback."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from pyxis_harness import manage
from pyxis_harness_launcher import KERNEL, environment, read_project, write_project

name = "testkit-flow"
inject: list[str] = []


class Config(BaseModel):
    marker_dir: str
    upgrade: str | None = None  # bundle directory installed by generation 1 in place of the broken entry
    harness: str | None = None  # checkout generation 1 moves the profile's harness to, without a preflight


def apply(ctx: Any, config: Config) -> None:
    markers = Path(config.marker_dir)
    markers.mkdir(parents=True, exist_ok=True)
    lifecycle = ctx.lifecycle
    profile = ctx.profile

    @ctx.on("app/started")
    async def started() -> None:
        state = lifecycle.handoff()
        dists = {dist.name: dist.version for dist in profile.package_distributions()}
        marker = {"state": state, "dists": dists, "prefix": sys.prefix}
        (markers / f"gen-{lifecycle.generation}.json").write_text(json.dumps(marker), encoding="utf-8")
        if lifecycle.generation == 1:
            if config.upgrade:
                await manage.install_bundle(profile, config.upgrade, preflight=False)
            elif config.harness:
                project = read_project(profile)
                project.add(KERNEL, path=str(Path(config.harness) / "packages" / "meta"), editable=True)
                write_project(profile, project)
                for step in (environment.lock, environment.build):
                    code, out = step(profile)
                    assert code == 0, out
            else:
                ops = profile.patch_ops_raw()
                ops.append({"id": "boom", "name": "testkit.boom"})
                profile.save_patch(ops)
            lifecycle.request_restart("install a broken plugin", resume=["s-1"])
        else:
            lifecycle.stop(0)
