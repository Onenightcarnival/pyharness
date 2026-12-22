from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from pyxis_harness import package_toml

DATA: dict[str, Any] = package_toml(__file__)
LIMITS: dict[str, Any] = DATA["LIMITS"]

Kind = Literal["skill", "plugin"]
KINDS: tuple[Kind, ...] = ("skill", "plugin")
Actor = Literal["agent", "user"]
RecordType = Literal["change", "rollback"]
Status = Literal["pending", "effective", "rejected", "failed", "rolled-back"]
CheckId = Literal["format", "checks", "approval"]
Outcome = Literal["passed", "failed", "skipped", "waiting"]
Removal = Literal["released", "deleted"]

ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PLUGIN_PREFIX = "pyh-"  # distribution name of a plugin made here: the plugin templates' own
SKILL_TEMPLATE_DESCRIPTION = "One sentence saying what this skill does and when to use it."


@dataclass(frozen=True)
class File:
    content: bytes
    executable: bool = False


Files = dict[str, File]  # one complete content: POSIX relative path -> file


def valid_id(value: object) -> bool:
    return isinstance(value, str) and len(value) <= LIMITS["ID_CHARS"] and ID.fullmatch(value) is not None


def dist_name(object_id: str) -> str:
    """Distribution name of a plugin made here."""
    return f"{PLUGIN_PREFIX}{object_id}"


def key(kind: str, object_id: str) -> str:
    return f"{kind}/{object_id}"


class EvolveError(Exception):
    """
    A refusal with a stable code; ``detail`` is for the caller, not for display.

    | code        | meaning                                                             |
    |-------------|---------------------------------------------------------------------|
    | `invalid`   | a kind, id, reason or version that does not hold                    |
    | `missing`   | no such object, record or version                                   |
    | `paused`    | changes to the object are paused                                    |
    | `unchanged` | the content equals the effective version                            |
    | `content`   | a directory that cannot be recorded                                 |
    | `directory` | a working copy outside the session's workspace                      |
    | `occupied`  | the target directory already holds files                            |
    | `state`     | the record or the host is not in a state that allows the action     |
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class Check(BaseModel):
    """One gate check of a record."""

    check: CheckId
    outcome: Outcome
    detail: str | None = None


class Record(BaseModel):
    """
    One ledger record: a submitted change or a rollback.

    | field             | meaning                                                                           |
    |-------------------|-----------------------------------------------------------------------------------|
    | `base`            | effective version when the record was made; ``None`` for a new object             |
    | `version`         | version a change produced or a rollback restored; ``None`` until a change applies |
    | `commit`          | git commit holding the complete content                                           |
    | `source`          | origin: ``session:<id>``, ``ui`` or ``manual``                                    |
    | `run`             | run of the session that submitted the record                                      |
    | `package_version` | ``project.version`` of a plugin's content                                         |

    | `status`      | meaning                                                         |
    |---------------|-----------------------------------------------------------------|
    | `pending`     | recorded; waits for the user's approval                         |
    | `effective`   | applied; a change has its version                               |
    | `rejected`    | declined by a check or by the user                              |
    | `failed`      | applying it failed; the version in effect before it stays       |
    | `rolled-back` | was in effect until a rollback to another version               |
    """

    id: str
    type: RecordType
    kind: Kind
    object: str
    base: int | None = None
    version: int | None = None
    commit: str
    actor: Actor
    source: str
    run: str | None = None
    reason: str
    time: str
    status: Status
    gate: list[Check] = Field(default_factory=list)
    error: str | None = None
    package_version: str | None = None


class Version(BaseModel):
    version: int
    commit: str
    record: str
    time: str
    package_version: str | None = None


class Managed(BaseModel):
    """
    A managed object.

    | field       | meaning                                                                        |
    |-------------|--------------------------------------------------------------------------------|
    | `effective` | version in use; ``None`` before the first change applies                       |
    | `package`   | distribution name a plugin keeps; absent: :func:`dist_name` of its id          |
    | `removed`   | the user took it out: ``released`` left the content in use, ``deleted`` did not |
    """

    kind: Kind
    id: str
    title: str
    effective: int | None = None
    paused: bool = False
    package: str | None = None
    removed: Removal | None = None
    versions: list[Version] = Field(default_factory=list, exclude=True)

    def current(self) -> Version | None:
        return next((v for v in self.versions if v.version == self.effective), None)

    def dist(self) -> str:
        return self.package or dist_name(self.id)
