"""Supervisor test driver: restart into a broken configuration or a broken package, then rollback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from pyxis_harness import manage

name = "testkit-flow"
inject: list[str] = []


class Config(BaseModel):
    marker_dir: str
    upgrade: str | None = None  # bundle directory installed by generation 1 in place of the broken entry


def apply(ctx: Any, config: Config) -> None:
    markers = Path(config.marker_dir)
    markers.mkdir(parents=True, exist_ok=True)
    lifecycle = ctx.lifecycle
    profile = ctx.profile

    @ctx.on("app/started")
    async def started() -> None:
        state = lifecycle.handoff()
        dists = {dist.name: dist.version for dist in profile.site_distributions()}
        marker = {"state": state, "dists": dists}
        (markers / f"gen-{lifecycle.generation}.json").write_text(json.dumps(marker), encoding="utf-8")
        if lifecycle.generation == 1:
            if config.upgrade:
                await manage.install_bundle(profile, config.upgrade, preflight=False)
            else:
                ops = profile.patch_ops_raw()
                ops.append({"id": "boom", "name": "testkit.boom"})
                profile.save_patch(ops)
            lifecycle.request_restart("install a broken plugin", resume=["s-1"])
        else:
            lifecycle.stop(0)
