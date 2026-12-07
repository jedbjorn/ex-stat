"""Turn a normalized Session into the numbers the report shows.

Everything here is task-agnostic and harness-agnostic. The result is plain data (dicts,
lists, numbers, strings), ready for JSON; the HTML and CSV are views of the same data.

"Active time" is time inside turns: from a prompt until the model stopped. Time the chat
sat idle between prompts is never counted, and every "time into the chat" is measured on
that active clock.
"""
from __future__ import annotations

import datetime as dt

from . import categories as cat
from .model import COMPACTION, COMPLETED, INTERRUPTED, OUTPUT_LIMIT, OUTPUT_LIMIT_HIT, RETRY, UNKNOWN, Session
from .util import iso, secs

HARNESS_LABELS = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode", "kimi": "Kimi"}
# How an event kind reads in a chat's `not_reported` list when its harness never logs it.
EVENT_GAPS = ((COMPACTION, "context compactions"), (OUTPUT_LIMIT_HIT, "output-limit hits"),
              (RETRY, "requests retried after an error"))


def _r(v, digits=1):
    return None if v is None else round(v, digits)


class _Clock:
    """Converts a wall-clock moment to seconds of active time since the chat began."""

    def __init__(self, session: Session):
        self.turns = [(t.start, t.end or t.start) for t in session.turns if t.start]

    def at(self, moment: dt.datetime | None) -> float | None:
        if moment is None or not self.turns:
            return None
        total = 0.0
        for start, end in self.turns:
            if moment <= start:
                break
            total += (min(moment, end) - start).total_seconds()
        return round(total, 1)


def _events(s: Session, kind: str) -> int | None:
    """How many events of a kind the log holds; None when this harness never logs that kind."""
    if kind in s.unrecorded_events:
        return None
    return sum(1 for e in s.events if e.kind == kind)


def _union_seconds(spans: list[tuple[dt.datetime, dt.datetime]]) -> float:
    """Total length of the spans, counting overlapping stretches once."""
    total = 0.0
    end = None
    for a, b in sorted(s for s in spans if s[0] and s[1] and s[1] > s[0]):
        if end is None or a > end:
            total += (b - a).total_seconds()
            end = b
        elif b > end:
            total += (b - end).total_seconds()
            end = b
    return total


def compute(s: Session) -> dict:
    clock = _Clock(s)
    main_calls = [c for c in s.tool_calls if not c.subagent]
    main_requests = [q for q in s.requests if not q.subagent]

    # ---- prompts and time
    prompts = []
    for i, t in enumerate(s.turns, 1):
        prompts.append(dict(index=i, time=iso(t.start), prompt=t.prompt, seconds=_r(secs(t.start, t.end)),
                            end_reason=t.end_reason, origin=t.origin))
    turn_seconds = [p["seconds"] or 0 for p in prompts]
    active = round(sum(turn_seconds), 1)
    spans = [(c.time, c.time + dt.timedelta(seconds=c.duration)) for c in main_calls
             if c.time and c.duration and c.duration > 0] + list(s.tool_spans)
    tool_s = round(min(_union_seconds(spans), active), 1)
    model_s = round(active - tool_s, 1)
    first_call = next((c for c in s.tool_calls if c.time), None)
    out_main = sum(q.output for q in main_requests)
    durations = [q.duration for q in main_requests if q.duration is not None]
    time = dict(
        active_seconds=active,
        longest_turn_seconds=max(turn_seconds) if turn_seconds else None,
        tool_seconds=tool_s,
        model_seconds=model_s,
        first_tool_call_seconds=clock.at(first_call.time) if first_call else None,
        requests=len(s.requests),
        subagent_requests=sum(1 for q in s.requests if q.subagent),
        seconds_per_request=_r(model_s / len(main_requests)) if main_requests else None,
        output_tokens_per_second=_r(out_main / model_s) if model_s > 0 and main_requests else None,
        logged_request_seconds=_r(sum(durations)) if durations and len(durations) == len(main_requests) else None,
    )

    # ---- tokens
    tok = {k: sum(getattr(q, k) for q in s.requests) for k in ("input", "cache_read", "cache_write", "output")}
    reasoning = [q.reasoning for q in s.requests if q.reasoning is not None]
    tokens = dict(
        tok,
        reasoning=sum(reasoning) if reasoning else None,
        total=sum(tok.values()),
        subagent_total=sum(q.input + q.cache_read + q.cache_write + q.output for q in s.requests if q.subagent),
        largest_request=max((q.input + q.cache_read + q.cache_write for q in s.requests), default=None),
        compactions=_events(s, COMPACTION),
        cost_usd=s.cost_usd,
        overhead_tokens=s.overhead_tokens,
    )

    # ---- tool calls
    servers: dict[str, dict] = {}
    kinds: dict[str, dict] = {}
    streak = longest = 0
    for c in s.tool_calls:
        failed = c.ok is False
        bucket = servers.setdefault(c.server, dict(server=c.server, calls=0, failed=0, tools={})) if c.server \
            else kinds.setdefault(c.category, dict(category=c.category, label=cat.LABELS.get(c.category, c.category),
                                                   calls=0, failed=0, tools={}))
        bucket["calls"] += 1
        bucket["failed"] += failed
        tool = bucket["tools"].setdefault(c.name, dict(name=c.name, calls=0, failed=0))
        tool["calls"] += 1
        tool["failed"] += failed
        if c.ok is not None:
            streak = streak + 1 if failed else 0
            longest = max(longest, streak)
    for bucket in list(servers.values()) + list(kinds.values()):
        bucket["tools"] = sorted(bucket["tools"].values(), key=lambda t: (-t["calls"], t["name"]))
    order = list(cat.LABELS)
    tools = dict(
        calls=len(s.tool_calls),
        failed=sum(1 for c in s.tool_calls if c.ok is False),
        no_result=sum(1 for c in s.tool_calls if c.ok is None),
        subagent_calls=sum(1 for c in s.tool_calls if c.subagent),
        longest_failure_run=longest,
        servers=sorted(servers.values(), key=lambda b: (-b["calls"], b["server"])),
        categories=sorted(kinds.values(), key=lambda b: order.index(b["category"]) if b["category"] in order else 99),
    )

    # ---- visual checks
    timed = [c for c in s.tool_calls if c.time]
    looks = [c for c in timed if c.returned_image]
    first, last = (looks[0], looks[-1]) if looks else (None, None)
    visual = dict(
        images=len(looks),
        first_image_time=iso(first.time) if first else None,
        first_image_seconds=clock.at(first.time) if first else None,
        calls_before_first=sum(1 for c in timed if c.time < first.time) if first else None,
        calls_after_first=sum(1 for c in timed if c.time > first.time) if first else None,
        calls_after_last=sum(1 for c in timed if c.time > last.time) if last else None,
        checks=[dict(time=iso(c.time), seconds=clock.at(c.time), tool=_tool_label(c), summary=c.summary)
                for c in looks],
    )

    # ---- web research
    searches = [c for c in s.tool_calls if c.category == cat.WEB_SEARCH]
    pages = [c for c in s.tool_calls if c.category == cat.WEB_FETCH]
    lookups = sorted(c.time for c in searches + pages if c.time)
    web = dict(
        searches=len(searches),
        queries=[q for c in searches for q in c.queries if q],
        pages=[c.url or c.summary for c in pages if c.url or c.summary],
        pages_opened=len(pages),
        first_lookup_time=iso(lookups[0]) if lookups else None,
        first_lookup_seconds=clock.at(lookups[0]) if lookups else None,
    )

    # ---- outcome
    ends = [t.end_reason for t in s.turns]
    outcome = dict(
        prompts=len(s.turns),
        follow_ups=max(len(s.turns) - 1, 0),
        automatic_turns=sum(1 for t in s.turns if t.origin == "auto"),
        completed=ends.count(COMPLETED), interrupted=ends.count(INTERRUPTED),
        output_limit=ends.count(OUTPUT_LIMIT), unknown=ends.count(UNKNOWN),
        output_limit_hits=_events(s, OUTPUT_LIMIT_HIT),
        retries=_events(s, RETRY),
    )

    timeline = [dict(time=iso(c.time), seconds=clock.at(c.time), tool=c.name, server=c.server,
                     category=c.category, ok=c.ok, duration=_r(c.duration, 2), image=c.returned_image,
                     summary=c.summary, error=c.error, queries=c.queries, url=c.url, subagent=c.subagent)
                for c in s.tool_calls]

    not_reported = []
    if tokens["reasoning"] is None:
        not_reported.append("reasoning tokens")
    if s.cost_usd is None:
        not_reported.append("cost")
    if not durations:
        not_reported.append("time per model request")
    if not s.effort:
        not_reported.append("effort setting")
    not_reported += [label for kind, label in EVENT_GAPS if kind in s.unrecorded_events]

    warnings = []
    if s.unparsed:
        kinds_seen = ", ".join(f"{k} ({v:,})" for k, v in sorted(s.unparsed.items(), key=lambda kv: -kv[1]))
        warnings.append(f"{sum(s.unparsed.values()):,} record(s) of a type ex-stat does not recognise were "
                        f"skipped: {kinds_seen}. Totals may be incomplete.")

    start = s.turns[0].start if s.turns else (s.requests[0].time if s.requests else None)
    ended = max((t.end for t in s.turns if t.end), default=None)
    return dict(
        id=s.session_id,
        identity=dict(harness=s.harness, harness_label=HARNESS_LABELS.get(s.harness, s.harness),
                      harness_version=s.harness_version, model_id=s.model_id, provider=s.provider,
                      effort=s.effort, title=s.title, working_dir=s.working_dir,
                      started=iso(start), ended=iso(ended)),
        prompts=prompts, time=time, tokens=tokens, tools=tools, visual=visual, web=web, outcome=outcome,
        events=[dict(time=iso(e.time), seconds=clock.at(e.time), kind=e.kind, detail=e.detail) for e in s.events],
        timeline=timeline,
        cross_check=_cross_check(s, tok),
        not_reported=not_reported,
        unparsed=dict(s.unparsed),
        warnings=warnings,
        notes=list(s.notes),
    )


def _tool_label(c) -> str:
    return f"{c.server}: {c.name}" if c.server else c.name


def _cross_check(s: Session, tok: dict) -> dict | None:
    """Compare the parsed token totals with the totals the harness itself kept."""
    theirs = s.harness_totals
    if not theirs:
        return None
    diff = {k: tok[k] - theirs[k] for k in tok if isinstance(theirs.get(k), int) and tok[k] != theirs[k]}
    # A harness total that also covers overhead may only ever be higher, by exactly that overhead.
    overhead = bool(diff) and bool(theirs.get("includes_overhead")) and all(v < 0 for v in diff.values())
    return dict(source=theirs.get("source"), matches=not diff or overhead,
                overhead_tokens=-sum(diff.values()) if overhead else 0,
                difference={} if overhead else diff, harness={k: theirs.get(k) for k in tok})
