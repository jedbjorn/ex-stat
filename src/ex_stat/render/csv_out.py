"""report.csv: one row per chat, the headline numbers only. report.json has everything."""
from __future__ import annotations

import csv
import io

COLUMNS = [
    ("id", lambda m: m["id"]),
    ("harness", lambda m: m["identity"]["harness"]),
    ("harness_version", lambda m: m["identity"]["harness_version"]),
    ("model_id", lambda m: m["identity"]["model_id"]),
    ("provider", lambda m: m["identity"]["provider"]),
    ("effort", lambda m: m["identity"]["effort"]),
    ("title", lambda m: m["identity"]["title"]),
    ("started", lambda m: m["identity"]["started"]),
    ("prompts", lambda m: m["outcome"]["prompts"]),
    ("active_seconds", lambda m: m["time"]["active_seconds"]),
    ("longest_turn_seconds", lambda m: m["time"]["longest_turn_seconds"]),
    ("tool_seconds", lambda m: m["time"]["tool_seconds"]),
    ("model_seconds", lambda m: m["time"]["model_seconds"]),
    ("first_tool_call_seconds", lambda m: m["time"]["first_tool_call_seconds"]),
    ("requests", lambda m: m["time"]["requests"]),
    ("seconds_per_request", lambda m: m["time"]["seconds_per_request"]),
    ("output_tokens_per_second", lambda m: m["time"]["output_tokens_per_second"]),
    ("tokens_input", lambda m: m["tokens"]["input"]),
    ("tokens_cache_read", lambda m: m["tokens"]["cache_read"]),
    ("tokens_cache_write", lambda m: m["tokens"]["cache_write"]),
    ("tokens_output", lambda m: m["tokens"]["output"]),
    ("tokens_reasoning", lambda m: m["tokens"]["reasoning"]),
    ("tokens_total", lambda m: m["tokens"]["total"]),
    ("largest_request_tokens", lambda m: m["tokens"]["largest_request"]),
    ("compactions", lambda m: m["tokens"]["compactions"]),
    ("cost_usd", lambda m: m["tokens"]["cost_usd"]),
    ("overhead_tokens", lambda m: m["tokens"]["overhead_tokens"]),
    ("tool_calls", lambda m: m["tools"]["calls"]),
    ("tool_calls_failed", lambda m: m["tools"]["failed"]),
    ("longest_failure_run", lambda m: m["tools"]["longest_failure_run"]),
    ("images_seen", lambda m: m["visual"]["images"]),
    ("first_image_seconds", lambda m: m["visual"]["first_image_seconds"]),
    ("web_searches", lambda m: m["web"]["searches"]),
    ("web_queries", lambda m: len(m["web"]["queries"])),
    ("web_pages_opened", lambda m: m["web"]["pages_opened"]),
    ("turns_completed", lambda m: m["outcome"]["completed"]),
    ("turns_interrupted", lambda m: m["outcome"]["interrupted"]),
    ("output_limit_hits", lambda m: m["outcome"]["output_limit_hits"]),
    ("unparsed_records", lambda m: sum(m["unparsed"].values())),
]


def render(report: dict) -> str:
    """Empty cells are numbers the harness does not report."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([name for name, _ in COLUMNS])
    for m in report["sessions"]:
        w.writerow(["" if (v := fn(m)) is None else v for _, fn in COLUMNS])
    return buf.getvalue()
