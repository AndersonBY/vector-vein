from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path


TIKTOKEN_CACHE_DIR = (Path(__file__).parent / "assets" / "tiktoken_cache").absolute()
os.environ["TIKTOKEN_CACHE_DIR"] = TIKTOKEN_CACHE_DIR.as_posix()

APP_ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)


def app_version() -> str:
    # PyInstaller puts version.txt beside the executables, outside _internal.
    version_file = APP_ROOT / "version.txt"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip()
    with (APP_ROOT / "pyproject.toml").open("rb") as project:
        return tomllib.load(project)["project"]["version"]


def _install_windowless_os_system_guard() -> None:
    """Prevent empty os.system('') ANSI-init calls from flashing a console window in GUI builds."""
    if os.name != "nt" or getattr(os.system, "_vv_windowless_guard", False):
        return
    orig_system = os.system

    def _guarded_system(command: str | bytes | os.PathLike[str] | os.PathLike[bytes], /) -> int:
        if isinstance(command, str) and not command.strip():
            stdout = sys.stdout
            if stdout is None or not hasattr(stdout, "isatty") or not stdout.isatty():
                return 0
        return orig_system(command)

    setattr(_guarded_system, "_vv_windowless_guard", True)
    setattr(_guarded_system, "_vv_orig_system", orig_system)
    setattr(os, "system", _guarded_system)


_install_windowless_os_system_guard()
