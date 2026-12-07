# Metrics

What each number in the report means and where it comes from. Every number is computed the same way for
every harness, from the normalized session each [adapter](adapters.md) produces. The names in brackets
are the keys in `report.json`.

## "not reported", "—" and 0

- **not reported** (`null` in JSON, an empty cell in CSV): the harness does not log this number, or this
  chat's log does not carry it. ex-stat never fills the gap with 0. The numbers this can apply to are
  reasoning tokens, cost, per-request time, the effort setting, the provider, the model id, and the
  three event counts (compactions, output-limit hits, retries) for a harness that never logs that kind
  of event. The `not_reported` list of each chat names the ones that apply, and the report's Notes
  repeat them.
- **—** in the HTML: there is nothing to measure. No tool calls means no time to first tool call; no
  images means no time of the first image. In JSON these are `null` too.
- **0** is a count of things that did not happen.

Event counts (compactions, retries, output-limit hits) count the records ex-stat recognises, and not
every harness writes every kind. Where a harness writes no such record the count is "not reported";
where it does, 0 means none happened. See [the table below](#events-each-harness-records).

## Prompts and turns

A **prompt** is a message that starts a turn of work; the **turn** runs until the model stops. The
report lists every prompt in the chat with its time, its text, how long the model worked on it and how
it ended (`prompts`). Prompts the harness started itself, such as a notice that a background task
finished, are marked "started by the harness" (`origin: "auto"`).

| Harness | A turn starts at | and ends at |
|---|---|---|
| Claude | a `user` record with typed text. Tool results, slash commands, command output, interruption markers and compaction summaries are not prompts. | the last assistant message or tool result before the next prompt |
| Codex | `task_started`; the prompt text comes from its `UserMessage` | `task_complete` or `turn_aborted` |
| OpenCode | a `user` message | the next `idle` message |
| Kimi | `turn.prompt` | `turn.ended` |

In OpenCode and Kimi a turn also ends when the next prompt arrives before the end was recorded. A turn
with no recorded end runs to the last record in the log.

How a turn ended (`end_reason`): **completed**, **interrupted**, **output limit**, or **not recorded**
when the log does not say.

## Time

All times are in seconds.

- **Active time** (`active_seconds`): the sum of all turns, each from its prompt until the model
  stopped. Time the chat sat idle between prompts is not counted.
- **Waiting on tools** (`tool_seconds`): the time covered by the main agent's tool calls, from each
  call's start to its end, with overlapping calls counted once, and never more than the active time. In
  OpenCode, a code cell that ran several tool calls counts as one span, because the calls' own times are
  not logged. It is approximate: it comes from the harness's own timestamps.
- **Model time** (`model_seconds`): active time minus time waiting on tools. It includes time to first
  token and any queueing.
- **Longest single prompt** (`longest_turn_seconds`).
- **Time to first tool call** (`first_tool_call_seconds`): active time from the first prompt to the
  first tool call. "Into the chat" anywhere in the report means active time, so idle gaps do not count.
- **Model requests** (`requests`): see [Requests](#requests). Sub-agent requests are included, and
  counted separately in `subagent_requests`.
- **Average model time per request** (`seconds_per_request`): model time divided by the main agent's
  requests. It is computed, not logged, so every harness has it.
- **Output tokens per second** (`output_tokens_per_second`): the main agent's output tokens divided by
  model time. Approximate, because model time is not only generation.
- **Logged request time** (`logged_request_seconds`, JSON only): the sum of the durations the harness
  logged for each request, when it logged one for every request. When it logged none, the chat's
  `not_reported` list says "time per model request".

## Requests

A **request** is one call to the model, as the harness records it:

| Harness | One request is |
|---|---|
| Claude | one assistant message. Claude writes a message once per content block, every line with the same message id and usage; it is counted once. |
| Codex | one `token_usage_record` |
| OpenCode | one `assistant` message |
| Kimi | one `usage.record` |

## Tokens

Counted over the whole chat, every prompt and every sub-agent request included.

- **Input, not cached** (`input`), **read from cache** (`cache_read`), **written to cache**
  (`cache_write`), **output** (`output`). Codex counts cached tokens inside its input figure and the
  others count them outside it; ex-stat subtracts them for Codex, so "input, not cached" means the same in
  every column.
- **Reasoning** (`reasoning`): part of output, not added to it. Not reported where the harness does not
  log it. OpenCode stores 0 when the provider does not report reasoning, so a chat where every request
  has 0 shows "not reported".
- **Total** (`total`): input + cache read + cache write + output.
- **Used by sub-agents** (`subagent_total`): the part of the total that sub-agents used.
- **Largest single request** (`largest_request`): the largest input + cache read + cache write of any one
  request, which is the context size at that point.
- **Context compactions** (`compactions`): see [events](#events-each-harness-records).
- **Cost** (`cost_usd`): only a cost the harness itself logged, in US dollars. It is that harness's
  estimate, not a bill. ex-stat does not price tokens. Claude's comes from its `cost-state` record;
  OpenCode's is the sum of its messages' costs, and is "not reported" when that sum is 0. Codex and Kimi
  log none.
- **Overhead tokens** (`overhead_tokens`): requests the harness made outside the conversation, such as
  writing the chat's title or summarising for compaction. They are not part of any total. Claude: the
  amount by which its `cost-state` totals exceed the conversation, when they are higher on every count.
  OpenCode: the amount by which the session's own totals exceed its messages. Kimi: the tokens of the
  separate session that wrote the chat's title. Codex: none. "none logged" in the HTML.

**Cross-check** (`cross_check`): where the harness keeps its own running totals, ex-stat compares its sum
with them and says in the Notes whether they match. Claude's `cost-state` record and Codex's running
thread total are used. A chat that was resumed or is still running can differ.

## Tool calls

A **tool call** is one use of a tool by the model:

| Harness | One tool call is |
|---|---|
| Claude | a `tool_use` block, paired with its `tool_result` by id; or a `server_tool_use` block (a tool the API runs, such as web search), which has no separate result and counts as succeeded |
| Codex | an `item_completed` event for `McpToolCall`, `CommandExecution`, `ImageView`, `Extension` (web search and page reads), `FileChange` or `CollabAgentToolCall`. The JavaScript "exec" cell that wraps them is not a call. |
| OpenCode | a `tool` part. In code mode the `execute` tool is a wrapper, and each call listed in its `state.metadata.toolCalls` is one call. |
| Kimi | a `tool.call` loop event, paired with its `tool.result` |

A code cell (Codex `exec`, OpenCode `execute`) that ran without calling any tool is still work the model
did. It is counted as one call named "code cell (no tool call)".

A **failure** is a call the harness marked as failed:

| Harness | Failed when |
|---|---|
| Claude | the `tool_result` has `is_error` |
| Codex | an MCP call's status is not `completed` or its result has `isError`; a command's status is `failed`; a file change is `failed` or `declined`; a sub-agent call is `failed`; a code cell with no tool call did not complete |
| OpenCode | the part's `state.status` is `error`; a call inside a code cell has a status other than `completed` or `success` |
| Kimi | the `tool.result` has `isError` or an `error` |

A call with no result in the log, usually because the chat was cut off, is neither ok nor failed. It is
counted under "Calls with no result logged" (`no_result`).

**Longest run of consecutive failures** (`longest_failure_run`): the most failed calls in a row, in time
order. Calls with no result are skipped, so they neither extend nor break a run.

Calls are grouped two ways (`servers`, `categories`):

- **By MCP server.** Each server gets its own block, with its tools under it. Server names are written one
  way for every harness (lower case, `_` as `-`), so `drive_it` in Codex and `drive-it` in Claude share a
  block. MCP tools are recognised from `mcp__<server>__<tool>` names (Claude), the server field (Codex) and
  `<server>.<tool>` names inside OpenCode code cells.
- **A harness's own tools, by kind of work**, so the same work lines up across harnesses even though every
  harness names its tools differently: shell / command line, file read / search, file write / edit, web
  search, web page fetch, image view, planning / notes, tool discovery / loading, sub-agents, code cell
  with no tool call, and other built-in tools. The table of names is in
  [`src/ex_stat/categories.py`](../src/ex_stat/categories.py). A few MCP servers that ship inside a
  harness and only do its bookkeeping (`ccd-turn`, `ccd-session`, `codex-app`) are filed as planning, not
  as servers.

## Visual checks

An image counts only if it actually reached the model, whichever tool produced it (`visual`):

| Harness | Counted when |
|---|---|
| Claude | a `tool_result` contains an `image` block |
| Codex | an `ImageView` item, or an MCP result containing an `image` |
| OpenCode | a tool part's content has a file with an `image/` type, unless the log says the model does not support image input. The log does not say which call in a code cell made an image, so each image is given to the next call in the cell that succeeded. |
| Kimi | a `tool.result` output contains an `image_url` |

The report gives the number of images, the active time of the first one, and how many tool calls came
before the first image, after the first image and after the last one.

## Web research

- **Web search calls** (`searches`): calls in the web search category, and **the queries** they sent.
- **Web pages opened** (`pages_opened`): calls in the web page fetch category, with their addresses.
- **First lookup**: active time of the first search or page read.

Calls to MCP servers are not counted here, even when they read web pages; they are in the Tool calls
section under their server.

## Outcome signals

- **Prompts sent** and **follow-up prompts** (every prompt after the first).
- **Started by the harness**: prompts the harness started itself.
- How prompts ended: **finished**, **interrupted**, **ended on the output limit**, **no recorded ending**.
- **Output-limit hits** and **requests retried after an error**: see below.

None of this says how good the result is.

## Events each harness records

| Event | Claude | Codex | OpenCode | Kimi |
|---|---|---|---|---|
| Context compaction | `compact_boundary` | `compacted` | not recorded as an event; the tokens show as overhead | `full_compaction.complete` |
| Output-limit hit | a response that stopped on `max_tokens` | not recorded | the harness's "output token limit" notice | a step that finished on `max_tokens` or `length` |
| Retry after an error | `api_error` | not recorded | not recorded | not recorded |

Where the table says "not recorded", the count shows as "not reported": ex-stat has nothing to count,
which is not the same as knowing it never happened. If a harness starts logging one of these, the new
record type shows up as an [unrecognised record](adapters.md) until an adapter learns it.
