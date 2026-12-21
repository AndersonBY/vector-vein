# @Author: Bi Ying
# @Date:   2024-06-09 11:47:37
from utilities.upgrade_backup import ensure_workspace_v1_upgrade_backup

# Imports below may normalize persisted settings or create cache files.
ensure_workspace_v1_upgrade_backup()

from .config import config  # noqa: E402
from .cache import cache  # noqa: E402


def __getattr__(name: str):
    if name in {"Settings", "DEFAULT_SETTINGS"}:
        from . import settings as _settings
        value = getattr(_settings, name)
        if name == "Settings":
            globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "cache",
    "config",
    "Settings",
    "DEFAULT_SETTINGS",
]
