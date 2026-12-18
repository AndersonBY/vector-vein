"""Collect the desktop Task Agent adapter and its dynamically loaded modules."""

from PyInstaller.utils.hooks import collect_submodules


hiddenimports = collect_submodules("task_agent")
