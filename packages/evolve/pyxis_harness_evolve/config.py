from __future__ import annotations

from pydantic import BaseModel

SETTINGS = ("skill_approval", "plugin_approval", "signals")  # edited on the page


class Config(BaseModel):
    """
    Entry config of evolve; the settings section edits the first three fields.

    | field             | meaning                                                                        |
    |-------------------|--------------------------------------------------------------------------------|
    | `skill_approval`  | a skill change by the agent waits for the user                                 |
    | `plugin_approval` | a plugin change by the agent waits for the user                                |
    | `signals`         | record which runs used managed objects, and the failed calls of their tools    |
    | `home`            | data directory; by default ``evolve`` under the profile's data                 |
    | `skills_presets`  | agent presets that see the managed skills; ``None``: all                       |
    """

    skill_approval: bool = False
    plugin_approval: bool = True
    signals: bool = True
    home: str | None = None
    skills_presets: list[str] | None = None
