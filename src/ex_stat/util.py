"""Small helpers shared by adapters, metrics and renderers."""
from __future__ import annotations

import datetime as dt
import json
import re

UTC = dt.UTC

_FRACTION = re.compile(r"\.(\d{6})\d+")
_TAGS = re.compile(r"</?pasted_content[^>]*>|<meta [^>]*/>")
_SPACE = re.compile(r"\s+")


def from_ms(ms) -> dt.datetime | None:
    if ms is None:
        return None
    return dt.datetime.fromtimestamp(ms / 1000, UTC)


def from_iso(s) -> dt.datetime | None:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    s = _FRACTION.sub(r".\1", s)        # Windows writes 7 fractional digits
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def iso(t: dt.datetime | None) -> str | None:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def secs(a: dt.datetime | None, b: dt.datetime | None) -> float | None:
    return round((b - a).total_seconds(), 3) if a and b else None


def clean_prompt(text: str) -> str:
    """Drop wrapper tags a harness adds around what the user typed."""
    return _TAGS.sub("", text or "").strip()


def one_line(text: str, limit: int = 0) -> str:
    text = _SPACE.sub(" ", text or "").strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


_SUMMARY_KEYS = ("command", "cmd", "query", "url", "file_path", "path", "filePath", "pattern",
                 "displayName", "description", "purpose", "title", "name", "prompt")


def summarize_args(args, limit: int = 160) -> str:
    """One line saying what a tool call asked for."""
    if args is None or args == {} or args == "":
        return ""
    if isinstance(args, str):
        return one_line(args, limit)
    if isinstance(args, dict):
        for key in _SUMMARY_KEYS:
            v = args.get(key)
            if isinstance(v, str) and v.strip():
                return one_line(v, limit)
    try:
        return one_line(json.dumps(args, ensure_ascii=False), limit)
    except (TypeError, ValueError):
        return one_line(str(args), limit)


def text_of(content, limit: int = 240) -> str:
    """Text of a tool result, whatever shape the harness stores it in."""
    if content is None:
        return ""
    if isinstance(content, str):
        return one_line(content, limit)
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict):
                parts.append(str(c.get("text") or ""))
            elif isinstance(c, str):
                parts.append(c)
        return one_line(" ".join(p for p in parts if p), limit)
    if isinstance(content, dict):
        return one_line(str(content.get("text") or content.get("message") or content), limit)
    return one_line(str(content), limit)


def read_jsonl(path, unparsed: dict[str, int] | None = None):
    """Yield the JSON object on each line. A line that is not JSON is counted, not fatal."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                if unparsed is not None:
                    unparsed["line that is not JSON"] = unparsed.get("line that is not JSON", 0) + 1
                continue
            if isinstance(row, dict):
                yield row
