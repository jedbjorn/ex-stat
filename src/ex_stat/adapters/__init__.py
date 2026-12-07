"""Harness adapters. Adding a harness means writing one adapter and listing it here."""
from __future__ import annotations

from ..model import SessionNotFound
from .base import Adapter
from .claude import ClaudeAdapter
from .codex import CodexAdapter
from .kimi import KimiAdapter
from .opencode import OpenCodeAdapter

ADAPTERS: tuple[type[Adapter], ...] = (ClaudeAdapter, CodexAdapter, OpenCodeAdapter, KimiAdapter)
NAMES = tuple(a.name for a in ADAPTERS)


def all_adapters() -> list[Adapter]:
    return [a() for a in ADAPTERS]


def split_id(session_id: str) -> tuple[str | None, str]:
    """"claude:e04f42f5" -> ("claude", "e04f42f5"). An id without a namespace gives (None, id)."""
    head, sep, rest = session_id.partition(":")
    if sep and head in NAMES:
        return head, rest
    return None, session_id


def find_adapter(session_id: str, adapters: list[Adapter] | None = None) -> tuple[Adapter, str]:
    """The adapter that owns a session id, and the id without its namespace."""
    adapters = adapters if adapters is not None else all_adapters()
    name, local = split_id(session_id)
    if name is None:
        raise SessionNotFound(
            f"'{session_id}' has no harness prefix; session ids look like claude:<id> "
            f"(harnesses: {', '.join(NAMES)})")
    for a in adapters:
        if a.name == name:
            return a, local
    raise SessionNotFound(f"no adapter for harness '{name}'")
