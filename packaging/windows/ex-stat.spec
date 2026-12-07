# PyInstaller spec: one folder holding two programs that share one runtime.
#
#   ex-stat.exe      console program, the command line
#   ex-stat-ui.exe   windowed program, the picker (no console window)
#
# Run through packaging/windows/build.ps1, which sets the folders.
import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

HERE = Path(SPECPATH)
ROOT = HERE.parent.parent
SRC = ROOT / "src"
ICON = str(HERE / "ex-stat.ico")
VERSION = re.search(r'^__version__ = "([^"]+)"', (SRC / "ex_stat" / "__init__.py").read_text(encoding="utf-8"),
                    re.M).group(1)
NUMBERS = tuple(int(n) for n in VERSION.split(".")[:3]) + (0,)

# Nothing in ex-stat uses these. Leaving out ssl and OpenSSL also means the shipped programs have
# no TLS client at all: ex-stat talks only to its own page on 127.0.0.1. hashlib falls back to
# Python's built-in hash functions.
EXCLUDES = ["tkinter", "unittest", "pydoc", "doctest", "test", "lib2to3", "setuptools", "pip", "distutils",
            "ssl", "_ssl", "_hashlib"]


def version_info(file_name: str, description: str) -> VSVersionInfo:
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS, mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1,
                          subtype=0x0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "Designs/OS"),
                StringStruct("FileDescription", description),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", file_name),
                StringStruct("LegalCopyright", "MIT License"),
                StringStruct("OriginalFilename", file_name),
                StringStruct("ProductName", "ex-stat"),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )


def program(entry: str, name: str, description: str, console: bool):
    analysis = Analysis([str(HERE / entry)], pathex=[str(SRC)], excludes=EXCLUDES, noarchive=False)
    exe = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name=name, console=console,
              icon=ICON, version=version_info(f"{name}.exe", description), upx=False)
    return exe, analysis.binaries, analysis.datas


cli = program("entry_cli.py", "ex-stat", "ex-stat command line", console=True)
ui = program("entry_ui.py", "ex-stat-ui", "ex-stat", console=False)
COLLECT(*cli, *ui, name="ex-stat", upx=False)
