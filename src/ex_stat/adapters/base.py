"""What every harness adapter offers."""
from __future__ import annotations

import datetime as dt

from ..model import AmbiguousSession, Session, SessionInfo, SessionNotFound


class Adapter:
    name = ""               # id namespace: "claude"
    label = ""              # shown to people: "Claude"

    def available(self) -> bool:
        """True when this harness has session data on this machine."""
        raise NotImplementedError

    def problem(self) -> str | None:
        """Why the harness's data cannot be read, when it is there but unusable."""
        return None

    def discover(self, since: dt.datetime | None = None, limit: int | None = None) -> list[SessionInfo]:
        """Sessions, newest first. Cheap: reads only what a list entry needs."""
        raise NotImplementedError

    def load(self, local_id: str) -> Session:
        """Parse one session. `local_id` is the id without the namespace; a unique prefix will do."""
        raise NotImplementedError

    def size(self, local_id: str) -> int:
        """Size of a session, to weight the progress bar. 0 if unknown."""
        return 0

    # -- helpers for subclasses
    def full_id(self, local_id: str) -> str:
        return f"{self.name}:{local_id}"

    def pick(self, wanted: str, candidates: list[str]) -> str:
        """Resolve an id or unique id prefix against the ids that exist."""
        if wanted in candidates:
            return wanted
        hits = sorted({c for c in candidates if c.startswith(wanted)}) if wanted else []
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise SessionNotFound(f"no {self.label} session matches '{wanted}'")
        shown = ", ".join(hits[:5]) + (" …" if len(hits) > 5 else "")
        raise AmbiguousSession(f"'{wanted}' matches {len(hits)} {self.label} sessions: {shown}")


def count(unparsed: dict[str, int], key: str) -> None:
    unparsed[key] = unparsed.get(key, 0) + 1
