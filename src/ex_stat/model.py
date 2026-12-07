"""The normalized Session: what every adapter produces and everything downstream reads.

Nothing here knows about a harness. A value a harness does not log is None, never 0.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

# How a turn ended.
COMPLETED = "completed"
INTERRUPTED = "interrupted"
OUTPUT_LIMIT = "output_limit"
UNKNOWN = "unknown"

# Event kinds.
COMPACTION = "compaction"
OUTPUT_LIMIT_HIT = "output_limit"
RETRY = "retry"


@dataclass
class Turn:
    """One prompt and the work the model did on it."""

    start: dt.datetime
    end: dt.datetime | None = None
    prompt: str = ""
    end_reason: str = UNKNOWN
    origin: str = "user"            # "user", or "auto" when the harness started the turn itself


@dataclass
class Request:
    """One model request. `input` is uncached input in every harness (adapters normalise this)."""

    time: dt.datetime | None
    input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    reasoning: int | None = None    # None: not reported
    duration: float | None = None   # seconds; None: not logged
    subagent: bool = False


@dataclass
class ToolCall:
    time: dt.datetime | None        # when the call started
    name: str                       # tool name, without any server prefix
    server: str | None = None       # MCP server, or None for the harness's own tools
    category: str = "other"
    ok: bool | None = True          # None: no result was logged (the call was cut off)
    duration: float | None = None   # seconds
    returned_image: bool = False    # an image actually reached the model
    queries: list[str] = field(default_factory=list)
    url: str | None = None
    summary: str = ""               # one line saying what was asked
    error: str = ""                 # start of the failure message
    subagent: bool = False


@dataclass
class Event:
    time: dt.datetime | None
    kind: str                       # COMPACTION, OUTPUT_LIMIT_HIT or RETRY
    detail: str = ""


@dataclass
class Session:
    harness: str
    session_id: str                 # namespaced: "claude:7c1d9e52-..."
    harness_version: str | None = None
    title: str | None = None
    working_dir: str | None = None
    model_id: str | None = None
    provider: str | None = None
    effort: str | None = None
    turns: list[Turn] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    # Wall-clock spans spent waiting on tools that no single ToolCall carries (a code cell
    # that wraps several calls). Added to the per-call spans when tool time is measured.
    tool_spans: list[tuple[dt.datetime, dt.datetime]] = field(default_factory=list)
    cost_usd: float | None = None           # only if the harness logged one
    overhead_tokens: int | None = None      # requests outside the conversation
    # The harness's own totals, when it keeps any, to check the parsed numbers against.
    harness_totals: dict | None = None
    # Event kinds this harness's log never records. Their counts are "not reported", not 0.
    unrecorded_events: frozenset[str] = frozenset()
    unparsed: dict[str, int] = field(default_factory=dict)   # record type -> count
    notes: list[str] = field(default_factory=list)           # adapter remarks for the report


@dataclass
class SessionInfo:
    """One row of a session list."""

    id: str                         # namespaced
    harness: str
    model: str | None = None
    started: dt.datetime | None = None
    prompt: str = ""                # first prompt
    title: str | None = None
    working_dir: str | None = None
    size: int = 0                   # bytes on disk, or rows for a database; weights the progress bar


class SessionNotFound(LookupError):
    pass


class AmbiguousSession(LookupError):
    pass
