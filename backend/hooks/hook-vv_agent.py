"""Collect the vv-agent App Server runtime used by the frozen CLI."""

from PyInstaller.utils.hooks import collect_all


datas, binaries, hiddenimports = collect_all("vv_agent")
