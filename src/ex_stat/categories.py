"""Sort tool calls into MCP servers and, for a harness's own tools, into kinds of work.

The same kind of work has a different tool name in every harness; the category is what
lets "shell" or "web search" line up across columns.
"""
from __future__ import annotations

SHELL = "shell"
FILE_READ = "file_read"
FILE_WRITE = "file_write"
WEB_SEARCH = "web_search"
WEB_FETCH = "web_fetch"
IMAGE_VIEW = "image_view"
PLANNING = "planning"
TOOL_DISCOVERY = "tool_discovery"
SUBAGENT = "subagent"
CODE_CELL = "code_cell"
MCP = "mcp"
OTHER = "other"

# Report order and labels.
LABELS = {
    SHELL: "Shell / command line",
    FILE_READ: "File read / search",
    FILE_WRITE: "File write / edit",
    WEB_SEARCH: "Web search",
    WEB_FETCH: "Web page fetch",
    IMAGE_VIEW: "Image view",
    PLANNING: "Planning / notes",
    TOOL_DISCOVERY: "Tool discovery / loading",
    SUBAGENT: "Sub-agents",
    CODE_CELL: "Code cell with no tool call",
    OTHER: "Other built-in tools",
}

_BY_NAME = {
    SHELL: ("bash", "powershell", "shell", "bashoutput", "killshell", "killbash", "taskoutput",
            "taskstop", "monitor", "exec_command", "write_stdin", "local_shell", "commandexecution"),
    FILE_READ: ("read", "grep", "glob", "ls", "list", "notebookread", "read_file", "list_dir",
                "grep_files", "codesearch"),
    FILE_WRITE: ("write", "edit", "multiedit", "notebookedit", "apply_patch", "patch", "filechange",
                 "strreplacefile", "writefile"),
    WEB_SEARCH: ("websearch", "web_search", "web.search"),
    WEB_FETCH: ("webfetch", "fetch", "fetchurl", "web_fetch", "open_page", "find_in_page"),
    IMAGE_VIEW: ("view_image", "imageview", "readmediafile"),
    PLANNING: ("todowrite", "todoread", "todolist", "settodolist", "taskcreate", "taskupdate",
               "tasklist", "taskget", "enterplanmode", "exitplanmode", "update_plan", "think"),
    TOOL_DISCOVERY: ("toolsearch", "select_tools", "search", "skill", "listmcpresourcestool",
                     "readmcpresourcetool", "tool_search"),
    SUBAGENT: ("agent", "task", "sendmessage", "listagents", "workflow", "collabagenttoolcall",
               "spawn_agent", "send_input", "wait_agent", "close_agent"),
}
_NAME_TO_CATEGORY = {name: cat for cat, names in _BY_NAME.items() for name in names}

# MCP servers that ship inside a harness and do its bookkeeping. They are the harness's own
# tools, not something the user plugged in, so they are filed by kind of work.
_HARNESS_SERVERS = {
    "ccd-turn": PLANNING,
    "ccd-session": PLANNING,
    "codex-app": PLANNING,
}


def normal_server(server: str) -> str:
    """One spelling per server, so "drive_it" (Codex) and "drive-it" (Claude) share a block."""
    return server.strip().lower().replace("_", "-")


def split_mcp(name: str) -> tuple[str | None, str]:
    """"mcp__drive-it__execute_script" or "drive-it.execute_script" -> ("drive-it", "execute_script")."""
    if name.startswith("mcp__"):
        rest = name[5:]
        server, sep, tool = rest.partition("__")
        if sep and tool:
            return normal_server(server), tool
        return None, name
    return None, name


def classify(name: str, server: str | None = None) -> tuple[str, str | None, str]:
    """Return (tool name, MCP server or None, category)."""
    if server is None:
        server, name = split_mcp(name)
    else:
        server = normal_server(server)
    if server is not None:
        harness_kind = _HARNESS_SERVERS.get(server)
        if harness_kind:
            return name, None, harness_kind
        return name, server, MCP
    return name, None, _NAME_TO_CATEGORY.get(name.lower(), OTHER)
