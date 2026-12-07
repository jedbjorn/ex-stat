"""Where things live on this machine.

The only place that knows about operating systems. Each harness location can be overridden
with an environment variable, which is also how you point ex-stat at a copy of another
machine's logs:

    EX_STAT_CLAUDE_DIR     the folder that holds projects/            (default ~/.claude)
    EX_STAT_CODEX_DIR      the folder that holds sessions/            (default ~/.codex)
    EX_STAT_OPENCODE_DB    the opencode.db file
    EX_STAT_KIMI_DIR       the kimi-desktop application data folder
    EX_STAT_REPORTS_DIR    where reports are written                  (default Documents/ex-stat)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

APP = "ex-stat"


def _env(name: str) -> Path | None:
    v = os.environ.get(name)
    return Path(v).expanduser() if v else None


def home() -> Path:
    return Path.home()


def claude_dir() -> Path:
    return _env("EX_STAT_CLAUDE_DIR") or home() / ".claude"


def codex_dir() -> Path:
    return _env("EX_STAT_CODEX_DIR") or home() / ".codex"


def opencode_db() -> Path:
    override = _env("EX_STAT_OPENCODE_DB")
    if override:
        return override
    # OpenCode uses the XDG layout on every system, Windows included.
    data = _env("XDG_DATA_HOME") or home() / ".local" / "share"
    return data / "opencode" / "opencode.db"


def kimi_dir() -> Path:
    override = _env("EX_STAT_KIMI_DIR")
    if override:
        return override
    if sys.platform == "win32":
        base = _env("APPDATA") or home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        base = home() / "Library" / "Application Support"
    else:
        base = _env("XDG_CONFIG_HOME") or home() / ".config"
    return base / "kimi-desktop"


def documents_dir() -> Path:
    if sys.platform == "win32":
        found = _windows_documents()
        if found:
            return found
    elif sys.platform != "darwin":
        try:
            out = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True,  # noqa: S607
                                 timeout=3, check=False).stdout.strip()
            if out and Path(out) != home():
                return Path(out)
        except (OSError, subprocess.SubprocessError):
            pass
    return home() / "Documents"


def _windows_documents() -> Path | None:
    """The real Documents folder, which may have been moved (OneDrive, a second drive)."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                        ("d", ctypes.c_ubyte * 8)]

        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        fid = GUID(0xFDD39AD0, 0x238F, 0x46AF,
                   (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        out = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32            # type: ignore[attr-defined]
        if shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) != 0:
            return None
        path = out.value
        ctypes.windll.ole32.CoTaskMemFree(out)      # type: ignore[attr-defined]
        return Path(path) if path else None
    except (OSError, AttributeError, ImportError):
        return None


def reports_dir() -> Path:
    return _env("EX_STAT_REPORTS_DIR") or documents_dir() / APP


def state_dir() -> Path:
    """Private scratch space: the picker's lock file and log."""
    if sys.platform == "win32":
        base = _env("LOCALAPPDATA") or home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = home() / "Library" / "Application Support"
    else:
        base = _env("XDG_STATE_HOME") or home() / ".local" / "state"
    return base / APP
