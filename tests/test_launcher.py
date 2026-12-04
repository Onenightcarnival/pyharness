"""Launcher, real processes: a profile's environment is bootstrapped, commands run inside it, the supervisor outside."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from pyxis_harness import Profile
from pyxis_harness_launcher import read_project

ROOT = Path(__file__).resolve().parents[1]


def pyh(home: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pyxis_harness_launcher.cli", "--home", str(home), *args],
        env={**os.environ, **env},
        capture_output=True,
        check=False,
        text=True,
        timeout=300,
    )


def test_without_a_command_the_launcher_prints_its_usage(home):
    proc = pyh(home)
    assert proc.returncode == 2 and "commands of the launcher" in proc.stdout
    assert not (home / "profiles").exists()


def test_a_command_runs_inside_the_profiles_environment(home):
    proc = pyh(home, "init", "-p", "lab", "--template", "empty")
    assert proc.returncode == 0, proc.stderr[-3000:]
    profile = Profile("lab", home=str(home))
    # The launcher wrote the project and built the environment; the harness inside it wrote the profile.
    assert read_project(profile).dependencies == ["pyxis-harness"]
    assert Path(profile.python()).is_relative_to(profile.envs) and profile.exists()
    assert profile.bundles() == [] and "profile 'lab'" in proc.stdout

    proc = pyh(home, "plugin", "list", "-p", "lab")
    assert proc.returncode == 0 and json.loads(proc.stdout)["bundles"][0]["bundle"] == "base"

    env = profile.env()
    proc = pyh(home, "upgrade", "-p", "lab")
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert "pyxis-harness → pyxis-harness" in proc.stdout and profile.env() == env  # this checkout: the same lock


def test_run_supervises_generations_of_the_environment(home, tmp_path):
    assert pyh(home, "init", "-p", "sup", "--template", "empty").returncode == 0
    profile = Profile("sup", home=str(home))
    markers = tmp_path / "markers"
    profile.save_patch([{"id": "flow", "name": "testkit.lifecycle_flow", "config": {"marker_dir": str(markers)}}])

    proc = pyh(home, "run", "-p", "sup", "--boot-timeout", "60")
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
    for generation in (1, 3):  # the workers ran on the environment's interpreter, not on the launcher's
        assert json.loads((markers / f"gen-{generation}.json").read_text())["prefix"] == str(profile.env())
    assert sys.prefix != str(profile.env())


def test_run_with_a_lifeline_stops_when_its_standard_input_closes(home):
    assert pyh(home, "init", "-p", "line", "--template", "empty").returncode == 0
    profile = Profile("line", home=str(home))
    command = [
        sys.executable,
        "-m",
        "pyxis_harness_launcher.cli",
        "--home",
        str(home),
        "run",
        "-p",
        "line",
        "--lifeline",
    ]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 120
        while not (profile.runtime / "ready-1.json").exists() and time.monotonic() < deadline:
            assert proc.poll() is None, "the supervisor exited before its worker was ready"
            time.sleep(0.2)
        time.sleep(1)
        assert proc.poll() is None  # it runs for as long as the line is held
        proc.stdin.close()  # what the exit of the program that started it does
        assert proc.wait(60) == 0
    finally:
        proc.kill()
    history = [json.loads(line) for line in (profile.runtime / "supervisor.log.jsonl").read_text().splitlines()]
    assert [(h["generation"], h["event"]) for h in history] == [(1, "ready"), (1, "exited")]
    assert not (profile.runtime / "supervisor.pid").exists()


def test_restart_into_a_broken_harness_rolls_back_to_the_previous_harness(home, tmp_path):
    assert pyh(home, "init", "-p", "sup", "--template", "empty").returncode == 0
    profile = Profile("sup", home=str(home))
    good_lock, good_env = profile.lock_path.read_text(), profile.env()

    broken = tmp_path / "checkout"  # another version of the harness: its worker does not start
    shutil.copytree(ROOT / "packages", broken / "packages", ignore=shutil.ignore_patterns("__pycache__", "dist"))
    shutil.copy(ROOT / "pyproject.toml", broken / "pyproject.toml")
    worker = broken / "packages" / "core" / "pyxis_harness" / "worker.py"
    future = "from __future__ import annotations\n"
    worker.write_text(worker.read_text().replace(future, future + 'raise RuntimeError("broken harness")\n', 1))

    # An upgrade to it is rejected by the preflight in the new environment; the profile stays as it is.
    proc = pyh(home, "upgrade", "-p", "sup", PYH_KERNEL_SOURCE=str(broken))
    assert proc.returncode == 1 and "broken harness" in proc.stderr and "upgrade rejected" in proc.stderr
    assert profile.lock_path.read_text() == good_lock and [env.name for env in profile.envs.iterdir()] == [
        good_env.name
    ]

    # Moved to it without a preflight, the profile does not boot: the supervisor goes back.
    markers = tmp_path / "markers"
    flow = {"marker_dir": str(markers), "harness": str(broken)}
    profile.save_patch([{"id": "flow", "name": "testkit.lifecycle_flow", "config": flow}])

    proc = pyh(home, "run", "-p", "sup", "--boot-timeout", "60")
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
    assert "RuntimeError: broken harness" in proc.stderr  # generation 2 ran the other harness
    # The lock went back, and with it the harness: generation 3 ran in the environment of generation 1.
    assert profile.lock_path.read_text() == good_lock and str(broken) not in good_lock
    for generation in (1, 3):
        assert json.loads((markers / f"gen-{generation}.json").read_text())["prefix"] == str(good_env)
