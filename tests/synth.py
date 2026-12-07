"""Small synthetic sessions in each harness's real on-disk format.

The record shapes are cut from real session logs; every value in them is invented. They
are written fresh for each test run, so no chat log is ever stored in the repository.

Each builder returns the adapter root to pass to the adapter (or set in the environment),
and documents the totals the session adds up to in a module constant the tests assert on.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

T0 = dt.datetime(2026, 1, 10, 10, 0, 0, tzinfo=dt.UTC)
IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}


def at(seconds: float) -> dt.datetime:
    return T0 + dt.timedelta(seconds=seconds)


def iso(seconds: float) -> str:
    return at(seconds).strftime("%Y-%m-%dT%H:%M:%S.") + f"{at(seconds).microsecond // 1000:03d}Z"


def ms(seconds: float) -> int:
    return int(at(seconds).timestamp() * 1000)


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    return path


# ====================================================================== Claude
CLAUDE_ID = "11111111-2222-4333-8444-555555555555"
CLAUDE_TOTALS = dict(input=2 + 3 + 4 + 5 + 6, cache_read=0 + 1000 + 1100 + 1200 + 1300,
                     cache_write=1000 + 100 + 100 + 100 + 50, output=50 + 30 + 80 + 40 + 20, reasoning=20 + 30)


def _c_usage(inp, cw, cr, out, thinking):
    return {"input_tokens": inp, "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr,
            "output_tokens": out, "output_tokens_details": {"thinking_tokens": thinking}}


def _c_assistant(t, mid, ref, blocks, usage, stop="tool_use", **extra):
    base = {"type": "assistant", "timestamp": iso(t), "sessionId": CLAUDE_ID, "version": "2.1.334",
            "entrypoint": "claude-desktop", "cwd": "C:\\Work\\Widgets", "isSidechain": False,
            "requestRef": ref, "effort": "high",
            "message": {"model": "claude-test-1", "id": mid, "type": "message", "role": "assistant",
                        "content": blocks, "stop_reason": stop, "usage": usage}}
    base.update(extra)
    return base


def _c_user(t, content, **extra):
    base = {"type": "user", "timestamp": iso(t), "sessionId": CLAUDE_ID, "version": "2.1.334",
            "entrypoint": "claude-desktop", "cwd": "C:\\Work\\Widgets", "isSidechain": False,
            "message": {"role": "user", "content": content}}
    base.update(extra)
    return base


def _c_result(t, tool_id, content, error=False):
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": content}
    if error:
        block["is_error"] = True
    return _c_user(t, [block])


def _c_request(t, rid):
    return {"type": "api-request", "id": rid, "timestamp": iso(t), "sessionId": CLAUDE_ID,
            "params": {"model": "claude-test-1", "output_config": {"effort": "high"}}}


def claude(root: Path, extra_rows: list[dict] | None = None, subagent: bool = False) -> Path:
    """Two prompts; five requests; five tool calls (one failed, one image, one web search)."""
    u1, u2, u3, u4, u5 = (_c_usage(2, 1000, 0, 50, 20), _c_usage(3, 100, 1000, 30, 0),
                          _c_usage(4, 100, 1100, 80, 30), _c_usage(5, 100, 1200, 40, 0),
                          _c_usage(6, 50, 1300, 20, 0))
    rows = [
        {"type": "queue-operation", "operation": "enqueue", "timestamp": iso(0), "sessionId": CLAUDE_ID},
        _c_user(0, "Can you connect to the widget MCP?", origin={"kind": "human"}),
        {"type": "attachment", "timestamp": iso(0), "sessionId": CLAUDE_ID, "attachment": {"type": "model"}},
        _c_request(0.2, "r1"),
        # one message, written once per content block, both lines carrying the same usage
        _c_assistant(1.0, "msg_1", "r1", [{"type": "thinking", "thinking": ""}], u1),
        _c_assistant(1.2, "msg_1", "r1", [{"type": "tool_use", "id": "toolu_1", "name": "mcp__widget__get_session",
                                           "input": {}}], u1),
        _c_result(2.2, "toolu_1", "{\"connected\":true}"),
        _c_request(2.3, "r2"),
        _c_assistant(3.3, "msg_2", "r2", [{"type": "text", "text": "Connected."}], u2, stop="end_turn"),
        {"type": "system", "subtype": "stop_hook_summary", "timestamp": iso(3.4), "sessionId": CLAUDE_ID},
        {"type": "custom-title", "customTitle": "Widget connection", "sessionId": CLAUDE_ID},
        _c_user(60, "\n\n<pasted_content id=\"ab12\">\nBuild the widget and check it.\n</pasted_content>",
                origin={"kind": "human"}),
        _c_request(60.1, "r3"),
        # two tool calls in one message: they run at the same time
        _c_assistant(62, "msg_3", "r3", [{"type": "tool_use", "id": "toolu_2", "name": "mcp__widget__capture_view",
                                          "input": {"purpose": "check the front"}}], u3),
        _c_assistant(62, "msg_3", "r3", [{"type": "tool_use", "id": "toolu_3", "name": "Bash",
                                          "input": {"command": "widget --build"}}], u3),
        _c_result(66, "toolu_2", [{"type": "text", "text": "captured"}, IMAGE]),
        _c_result(67, "toolu_3", "exit code 1: no such widget", error=True),
        _c_request(67.1, "r4"),
        _c_assistant(70, "msg_4", "r4", [{"type": "tool_use", "id": "toolu_4", "name": "WebSearch",
                                          "input": {"query": "widget build flags"}}], u4),
        _c_result(72, "toolu_4", "results"),
        _c_request(72.1, "r5"),
        _c_assistant(74, "msg_5", "r5", [{"type": "tool_use", "id": "toolu_5", "name": "mcp__ccd_turn__update_plan",
                                          "input": {"steps": ["build"]}}], u5),
        _c_result(74.5, "toolu_5", "ok"),
        _c_assistant(80, "msg_5", "r5", [{"type": "text", "text": "Done."}], u5, stop="end_turn"),
        {"type": "custom-title", "customTitle": "Widget build", "sessionId": CLAUDE_ID},
        {"type": "cost-state", "sessionId": CLAUDE_ID, "totalCostUSD": 0.4321, "modelUsage": {"claude-test-1": {
            "inputTokens": CLAUDE_TOTALS["input"], "outputTokens": CLAUDE_TOTALS["output"],
            "thinkingTokens": CLAUDE_TOTALS["reasoning"], "cacheReadInputTokens": CLAUDE_TOTALS["cache_read"],
            "cacheCreationInputTokens": CLAUDE_TOTALS["cache_write"]}}},
    ] + (extra_rows or [])
    folder = root / "projects" / "C--Work-Widgets"
    write_jsonl(folder / f"{CLAUDE_ID}.jsonl", rows)
    if subagent:
        sub = [
            dict(_c_user(63, "Look something up."), isSidechain=True, agentId="a1"),
            dict(_c_assistant(64, "msg_s1", None, [{"type": "tool_use", "id": "toolu_s1", "name": "WebFetch",
                                                    "input": {"url": "https://example.com/widgets"}}],
                              _c_usage(10, 0, 0, 5, 0)), isSidechain=True, agentId="a1"),
            dict(_c_result(65, "toolu_s1", "page text"), isSidechain=True, agentId="a1"),
        ]
        write_jsonl(folder / CLAUDE_ID / "subagents" / "agent-a1.jsonl", sub)
    return root


# ====================================================================== Codex
CODEX_ID = "0aaaaaaa-bbbb-7ccc-8ddd-eeeeeeeeeeee"
CODEX_TOTALS = dict(input=(1000 - 800) + (2000 - 1500) + (500 - 400), cache_read=800 + 1500 + 400,
                    cache_write=0, output=50 + 70 + 5, reasoning=10)


def _x(t, kind, payload):
    return {"timestamp": iso(t), "type": kind, "payload": payload}


def _x_item(t, turn, item, start=None, end=None):
    p = {"type": "item_completed", "thread_id": CODEX_ID, "turn_id": turn, "item": item}
    if start is not None:
        p.update(started_at_ms=ms(start), completed_at_ms=ms(end))
    return _x(t, "event_msg", p)


def _x_usage(t, turn, inp, cached, out, reasoning, thread):
    u = dict(input_tokens=inp, cached_input_tokens=cached, cache_write_input_tokens=0, output_tokens=out,
             reasoning_output_tokens=reasoning, total_tokens=inp + out)
    th = dict(input_tokens=thread[0], cached_input_tokens=thread[1], cache_write_input_tokens=0,
              output_tokens=thread[2], reasoning_output_tokens=thread[3], total_tokens=thread[0] + thread[2])
    return _x(t, "token_usage_record", {"thread_id": CODEX_ID, "turn_id": turn, "usage": u, "thread_token_usage": th})


def codex(root: Path, extra_rows: list[dict] | None = None) -> Path:
    """Two prompts (the second interrupted); three requests; six tool calls."""
    mcp = {"type": "McpToolCall", "server": "widget_server", "tool": "get_session", "arguments": {},
           "status": "completed", "result": {"content": [{"type": "text", "text": "ok"}], "isError": False},
           "duration": {"secs": 1, "nanos": 500000000}}
    capture = dict(mcp, tool="capture_view", arguments={"purpose": "check the front"},
                   result={"content": [{"type": "text", "text": "captured"}, {"type": "image", "data": "AAAA"}],
                           "isError": False})
    rows = [
        _x(0, "session_meta", {"id": CODEX_ID, "session_id": CODEX_ID, "timestamp": iso(0), "cwd": "C:\\Work\\Widgets",
                               "originator": "Codex Desktop", "cli_version": "0.173.0", "thread_source": "user",
                               "source": "vscode", "model_provider": "openai"}),
        _x(0.1, "event_msg", {"type": "task_started", "turn_id": "t1"}),
        _x(0.2, "turn_context", {"turn_id": "t1", "model": "gpt-test-1", "effort": "high"}),
        _x_item(0.3, "t1", {"type": "UserMessage", "content": [{"type": "text", "text": "Build the widget\\\nand check it."}]}),
        # a cell that only lists tools: counted as a code cell with no tool call
        _x(1, "response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "c1", "input": "text(ALL_TOOLS)"}),
        _x_usage(1.1, "t1", 1000, 800, 50, 10, (1000, 800, 50, 10)),
        _x(1.5, "response_item", {"type": "custom_tool_call_output", "call_id": "c1",
                                  "output": [{"type": "input_text", "text": "Script completed\nWall time 0.0 seconds"}]}),
        # a cell that wraps real calls: only the calls are counted
        _x(2, "response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "c2", "input": "await tools.x()"}),
        _x_item(3.5, "t1", mcp, 2, 3.5),
        _x_item(6, "t1", capture, 4, 6),
        _x(6.1, "response_item", {"type": "custom_tool_call_output", "call_id": "c2",
                                  "output": [{"type": "input_text", "text": "Script completed"}]}),
        _x_item(8, "t1", {"type": "CommandExecution", "command": ["pwsh", "-Command", "widget --build"],
                          "parsed_cmd": [{"type": "unknown", "cmd": "widget --build"}], "status": "failed",
                          "aggregated_output": "no such widget"}, 7, 8),
        _x_item(9, "t1", {"type": "Extension", "kind": "web.search", "query": "widget ...",
                          "action": {"type": "search", "query": None, "queries": ["widget flags", "widget docs"]}}, 8.5, 9),
        _x_item(10, "t1", {"type": "ImageView", "path": "file:///C:/Work/Widgets/front.png"}, 9.9, 10),
        _x_item(10.5, "t1", {"type": "Reasoning", "summary_text": []}, 10, 10.5),
        _x_usage(11, "t1", 2000, 1500, 70, 0, (3000, 2300, 120, 10)),
        _x(12, "event_msg", {"type": "task_complete", "turn_id": "t1", "duration_ms": 11900}),
        _x(100, "event_msg", {"type": "task_started", "turn_id": "t2"}),
        _x_item(100.1, "t2", {"type": "UserMessage", "content": [{"type": "text", "text": "Now paint it."}]}),
        _x_usage(102, "t2", 500, 400, 5, 0, (3500, 2700, 125, 10)),
        _x(103, "event_msg", {"type": "turn_aborted", "turn_id": "t2", "reason": "interrupted"}),
    ] + (extra_rows or [])
    write_jsonl(root / "sessions" / "2026" / "01" / "10" / f"rollout-2026-01-10T11-00-00-{CODEX_ID}.jsonl", rows)
    write_jsonl(root / "session_index.jsonl", [{"id": CODEX_ID, "thread_name": "Widget build"}])
    # a guardian review thread: a separate file that must not be listed
    other = "0bbbbbbb-bbbb-7ccc-8ddd-eeeeeeeeeeee"
    write_jsonl(root / "sessions" / "2026" / "01" / "10" / f"rollout-2026-01-10T11-05-00-{other}.jsonl", [
        _x(300, "session_meta", {"id": other, "timestamp": iso(300), "thread_source": "guardian_review",
                                 "source": {"subagent": {"other": "guardian"}}}),
        _x_item(301, "g1", {"type": "UserMessage", "content": [{"type": "text", "text": "Review this."}]}),
    ])
    return root


# ====================================================================== OpenCode
OPENCODE_ID = "ses_aaaa1111bbbb2222cccc3333"
OPENCODE_TOTALS = dict(input=100 + 200 + 50, cache_read=0 + 900 + 1000, cache_write=0, output=20 + 40 + 10)
OPENCODE_OVERHEAD = 5000


def opencode(path: Path, extra_messages: list[tuple[str, dict]] | None = None) -> Path:
    """Two prompts; three requests; one code cell with two calls, one plain shell call, one web search."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
        create table session_v2 (id text primary key, parent_id text, directory text, title text, version text,
            cost real, tokens_input integer, tokens_output integer, tokens_reasoning integer,
            tokens_cache_read integer, tokens_cache_write integer, model text, time_created integer,
            time_updated integer);
        create table session_message (id text primary key, session_id text, type text, seq integer,
            time_created integer, time_updated integer, data text);
        create table session_part (message_id text, session_id text, ordinal integer, type text, call_id text,
            time_created integer, time_updated integer, data text);
        create table credential (id text primary key, secret text);
        create table account (id text primary key, email text);
        insert into credential values ('c1', 'never read me');
        insert into account values ('a1', 'never read me');
    """)
    t = OPENCODE_TOTALS
    db.execute("insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        OPENCODE_ID, None, "C:/Work/Widgets", "Widget build", "2.4.5", 0.0123,
        t["input"] + OPENCODE_OVERHEAD, t["output"], 0, t["cache_read"], 0,
        json.dumps({"id": "open-test-1", "providerID": "testprov", "variant": "high"}), ms(0), ms(200)))
    # a sub-agent session: has a parent, so it is not listed
    db.execute("insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        "ses_child", OPENCODE_ID, "C:/Work/Widgets", "child", "2.4.5", 0, 0, 0, 0, 0, 0, "{}", ms(5), ms(6)))

    def assistant(start, end, inp, out, read, finish="tool-calls", cost=0.004):
        return ("assistant", {"time": {"created": ms(start), "completed": ms(end)}, "finish": finish, "cost": cost,
                              "tokens": {"input": inp, "output": out, "reasoning": 0, "cache": {"read": read, "write": 0}}})

    messages = [
        ("user", {"text": "Can you connect to the widget MCP?", "time": {"created": ms(0)}}),
        assistant(0.1, 2, 100, 20, 0, cost=0.0041),
        ("idle", {"time": {"created": ms(3)}, "outcome": "succeeded"}),
        ("user", {"text": "Build the widget and check it.", "time": {"created": ms(60)}}),
        assistant(60.1, 70, 200, 40, 900, cost=0.0041),
        ("synthetic", {"text": "Your last response hit the output token limit (stop reason: length).",
                       "time": {"created": ms(71)}}),
        assistant(71.1, 90, 50, 10, 1000, finish="stop", cost=0.0041),
        ("idle", {"time": {"created": ms(91)}, "outcome": "succeeded"}),
    ] + (extra_messages or [])
    for seq, (typ, data) in enumerate(messages):
        created = (data.get("time") or {}).get("created", ms(seq))
        db.execute("insert into session_message values (?,?,?,?,?,?,?)",
                   (f"msg_{seq}", OPENCODE_ID, typ, seq, created, created, json.dumps(data)))

    def tool(name, start, end, state):
        return {"type": "tool", "id": f"call_{start}", "name": name, "state": state,
                "time": {"created": ms(start), "ran": ms(start), "completed": ms(end)}}

    parts = [
        ("text", {"type": "text", "text": "I'll connect."}),
        ("tool", tool("execute", 1, 1.5, {"status": "completed", "input": {"code": "return 1"},
                                          "content": [{"type": "text", "text": "1"}], "metadata": {"toolCalls": []}})),
        ("tool", tool("execute", 62, 66, {
            "status": "completed", "input": {"code": "await tools['widget'].capture_view({})"},
            "content": [{"type": "text", "text": "ok"}, {"type": "file", "mime": "image/png", "uri": "x"}],
            "metadata": {"toolCalls": [{"tool": "widget.get_session", "status": "completed"},
                                       {"tool": "widget.capture_view", "status": "error"}]}})),
        ("tool", tool("shell", 67, 68, {"status": "error", "input": {"command": "widget --build"},
                                        "content": [{"type": "text", "text": "no such widget"}]})),
        ("tool", tool("websearch", 72, 73, {"status": "completed", "input": {"query": "widget build flags"},
                                            "content": [{"type": "text", "text": "results"}]})),
        ("reasoning", {"type": "reasoning", "text": "thinking"}),
    ]
    for n, (typ, data) in enumerate(parts):
        created = (data.get("time") or {}).get("created", ms(n))
        db.execute("insert into session_part values (?,?,?,?,?,?,?,?)",
                   ("msg_1", OPENCODE_ID, n, typ, None, created, created, json.dumps(data)))
    db.commit()
    db.close()
    return path


def opencode_v1(path: Path) -> Path:
    """An OpenCode 1.x database: the tables ex-stat reads are not there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("create table session (id text primary key); create table message (id text primary key);")
    db.close()
    return path


# ====================================================================== Kimi
KIMI_ID = "conv-aaaa1111bbbb2222cccc3333"
KIMI_KEY = "agent:main:main:conversation:99999999-aaaa-bbbb-cccc-dddddddddddd"
KIMI_TOTALS = dict(input=600 + 50 + 300, cache_read=1200 + 1800 + 0, cache_write=0, output=19 + 5 + 400)
KIMI_TITLE_TOKENS = 700 + 10


def _k_loop(t, event):
    return {"type": "context.append_loop_event", "agentId": "main", "event": event, "time": ms(t)}


def _k_usage(t, other, read, out, scope="turn"):
    return {"type": "usage.record", "agentId": "main", "model": "kimi-test-1", "usageScope": scope, "time": ms(t),
            "usage": {"inputOther": other, "output": out, "inputCacheRead": read, "inputCacheCreation": 0}}


def kimi(root: Path, extra_rows: list[dict] | None = None) -> Path:
    """Two prompts; three requests (one a compaction); three tool calls; a title session beside it."""
    sessions = root / "daimon-share" / "daimon" / "runtime" / "kimi-code" / "home" / "sessions" / "wd_10-00-00-abcd"
    rows = [
        {"type": "metadata", "protocol_version": "1.5", "created_at": ms(0)},
        {"type": "profile.bind", "agentId": "main", "modelAlias": "kimi-test-1", "thinkingEffort": "high", "time": ms(0)},
        {"type": "tools.register_user_tool", "name": "WebSearch", "time": ms(0)},
        {"type": "turn.prompt", "agentId": "main", "origin": {"kind": "user"}, "turnId": 0, "time": ms(0),
         "input": [{"type": "text", "text": "<meta awareness=\"low\" timestamp=\"2026-01-10 11:00\" />\ncan you connect?"}]},
        _k_loop(0.1, {"type": "step.begin", "turnId": "0", "step": 1}),
        _k_usage(2, 600, 1200, 19),
        _k_loop(2.1, {"type": "tool.call", "toolCallId": "tool_1", "name": "mcp__widget__get_session", "args": {}}),
        _k_loop(3.1, {"type": "tool.result", "toolCallId": "tool_1", "result": {"output": "ok", "durationMs": 1000}}),
        _k_loop(3.2, {"type": "step.end", "turnId": "0", "step": 1, "finishReason": "tool_use",
                      "llmFirstTokenLatencyMs": 1500, "llmStreamDurationMs": 400}),
        {"type": "turn.ended", "agentId": "main", "turnId": 0, "reason": "completed", "time": ms(5)},
        {"type": "token_counting.turn_recorded", "agentId": "main", "time": ms(5)},
        {"type": "turn.prompt", "agentId": "main", "origin": {"kind": "user"}, "turnId": 1, "time": ms(60),
         "input": [{"type": "text", "text": "build it and check it"}]},
        _k_usage(62, 50, 1800, 5),
        _k_loop(62.1, {"type": "tool.call", "toolCallId": "tool_2", "name": "mcp__widget__capture_view",
                       "args": {"purpose": "check the front"}}),
        _k_loop(64.1, {"type": "tool.result", "toolCallId": "tool_2", "result": {
            "output": [{"type": "text", "text": "captured"}, {"type": "image_url", "image_url": {"url": "x"}}],
            "durationMs": 2000}}),
        _k_loop(65, {"type": "tool.call", "toolCallId": "tool_3", "name": "Bash", "args": {"command": "widget --build"}}),
        _k_loop(66, {"type": "tool.result", "toolCallId": "tool_3", "result": {
            "output": "no such widget", "isError": True, "durationMs": 1000}}),
        {"type": "full_compaction.begin", "agentId": "main", "time": ms(70)},
        _k_usage(75, 300, 0, 400, scope="session"),
        {"type": "context.apply_compaction", "agentId": "main", "tokensBefore": 200000, "tokensAfter": 20000, "time": ms(76)},
        {"type": "full_compaction.complete", "agentId": "main", "time": ms(76)},
        {"type": "turn.ended", "agentId": "main", "turnId": 1, "reason": "completed", "time": ms(80)},
    ] + (extra_rows or [])
    conv = sessions / KIMI_ID
    write_jsonl(conv / "agents" / "main" / "wire.jsonl", rows)
    (conv / "state.json").write_text(json.dumps({
        "id": KIMI_ID, "cwd": "C:/Work/Widgets", "createdAt": ms(0), "updatedAt": ms(80),
        "custom": {"sessionKind": "conversation", "conversationKey": KIMI_KEY}}), encoding="utf-8")
    title = sessions / "ctitle-0000-1111"
    write_jsonl(title / "agents" / "main" / "wire.jsonl", [
        {"type": "metadata", "protocol_version": "1.5"},
        {"type": "turn.prompt", "agentId": "main", "time": ms(1), "input": [{"type": "text", "text": "Write a title."}]},
        _k_usage(1.5, 700, 0, 10),
    ])
    (title / "state.json").write_text(json.dumps({
        "id": "ctitle-0000-1111", "createdAt": ms(1),
        "custom": {"sessionKind": "conversation-title", "runId": KIMI_KEY}}), encoding="utf-8")
    titles = root / "kimi-agent" / "conversation-titles.json"
    titles.parent.mkdir(parents=True, exist_ok=True)
    titles.write_text(json.dumps({KIMI_KEY: "Widget build"}), encoding="utf-8")
    # things ex-stat must never open
    (root / "auth").mkdir(parents=True, exist_ok=True)
    (root / "auth" / "token.json").write_text('{"token":"never read me"}', encoding="utf-8")
    return root
