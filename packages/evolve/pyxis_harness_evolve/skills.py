from __future__ import annotations

from collections.abc import Callable
from typing import Any, NotRequired

from langchain.agents.middleware import AgentMiddleware, AgentState

LABEL = "evolve"  # the live skills are mounted at /skills/evolve/
LISTED = "skills_metadata"  # the loop's skill listing, kept in the thread's state


class Seen(AgentState):
    evolve_skills: NotRequired[str]  # revision of the managed skills the thread's listing was read at


class SkillRefresh(AgentMiddleware):
    """
    Has the loop list the skills again when the managed ones changed.

    The loop reads the listing once per thread and keeps it in the thread's state; this middleware runs before
    the loop's own, at the start of a run, and clears the kept listing when the thread read it at another
    revision. A skill's files are read from the directory at each use and need no refresh.
    """

    state_schema = Seen

    def __init__(self, revision: Callable[[], str]) -> None:
        super().__init__()
        self.revision = revision

    def before_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        current = self.revision()
        if state.get("evolve_skills") == current:
            return None
        return {"evolve_skills": current, **({LISTED: None} if state.get(LISTED) is not None else {})}

    async def abefore_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return self.before_agent(state, runtime)
