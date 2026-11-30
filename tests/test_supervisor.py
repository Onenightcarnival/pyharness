"""Process model, real processes: exit 75 → restart; boot failure → rollback to last-known-good, packages included."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys

from pyxis_harness import Profile, manage


def test_restart_into_broken_config_rolls_back(home, tmp_path):
    profile = Profile.init("sup", template="empty", home=str(home))
    markers = tmp_path / "markers"
    profile.save_patch([{"id": "flow", "name": "testkit.lifecycle_flow", "config": {"marker_dir": str(markers)}}])

    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, "-m", "pyxis_harness.cli", "--home", str(home), "run", "-p", "sup", "--boot-timeout", "60"],
        env=env,
        capture_output=True,
        check=False,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]

    history = [json.loads(line) for line in (profile.runtime / "supervisor.log.jsonl").read_text().splitlines()]
    assert [(h["generation"], h["event"]) for h in history] == [
        (1, "ready"),
        (1, "exited"),
        (2, "boot-failed"),
        (2, "rolled-back"),
        (3, "ready"),
        (3, "exited"),
    ]
    assert history[1]["code"] == 75
    assert "boom during app/ready" in history[2]["error"]

    gen1 = json.loads((markers / "gen-1.json").read_text())
    gen3 = json.loads((markers / "gen-3.json").read_text())
    assert gen1["state"] is None
    assert gen3["state"]["resume"] == ["s-1"]
    assert gen3["state"]["rollback"]["failed_generation"] == 2
    assert "boom" not in json.dumps(profile.patch_ops_raw())  # broken entry: rolled back
    assert not (markers / "gen-2.json").exists()
    # Hand-off: committed by generation 3; nothing left for a later start.
    assert not (profile.runtime / "resume.json").exists()
    assert not (profile.runtime / "rollback.json").exists()
    assert [p.name for p in profile.runtime.glob("ready-*.json")] == ["ready-3.json"]


def test_restart_into_a_broken_package_rolls_back_to_the_previous_one(home, tmp_path, example_bundle):
    profile = Profile.init("sup", template="empty", home=str(home))
    assert asyncio.run(manage.install_bundle(profile, example_bundle, preflight=False))["application"] == "saved"
    broken = tmp_path / "broken"
    shutil.copytree(example_bundle, broken)
    (broken / "pyproject.toml").write_text((broken / "pyproject.toml").read_text().replace('"0.1.0"', '"0.2.0"'))
    (broken / "pyxis_harness_audit" / "__init__.py").write_text('raise ImportError("broken upgrade")\n')
    markers = tmp_path / "markers"
    flow = {"marker_dir": str(markers), "upgrade": str(broken)}
    profile.save_patch([{"id": "flow", "name": "testkit.lifecycle_flow", "config": flow}])

    proc = subprocess.run(
        [sys.executable, "-m", "pyxis_harness.cli", "--home", str(home), "run", "-p", "sup", "--boot-timeout", "60"],
        env=dict(os.environ),
        capture_output=True,
        check=False,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]

    history = [json.loads(line) for line in (profile.runtime / "supervisor.log.jsonl").read_text().splitlines()]
    assert [(h["generation"], h["event"]) for h in history] == [
        (1, "ready"),
        (1, "exited"),
        (2, "boot-failed"),
        (2, "rolled-back"),
        (3, "ready"),
        (3, "exited"),
    ]
    assert "broken upgrade" in history[2]["error"]
    installed = {"pyxis-harness-audit": "0.1.0"}
    assert json.loads((markers / "gen-1.json").read_text())["dists"] == installed
    gen3 = json.loads((markers / "gen-3.json").read_text())
    assert gen3["dists"] == installed  # the package went back as well
    assert gen3["prefix"] == str(profile.env())  # a generation runs on the interpreter of the profile's environment
    assert {d.name: d.version for d in profile.package_distributions()} == installed
    lock = profile.lock_path.read_text()
    assert "pyxis_harness_audit-0.1.0-" in lock and "pyxis_harness_audit-0.2.0-" not in lock
