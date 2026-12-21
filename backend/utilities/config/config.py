# @Author: Bi Ying
# @Date:   2024-06-06 02:09:59
# config.py
import atexit
from collections.abc import Mapping
from copy import deepcopy
import ctypes
import json
import logging
import os
from pathlib import Path
import stat
import tempfile
import threading
from threading import Lock, RLock
import time
from typing import Any


logger = logging.getLogger(__name__)

_MOVEFILE_REPLACE_EXISTING = 0x1
_MOVEFILE_WRITE_THROUGH = 0x8

if os.name == "nt":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _MOVE_FILE_EX_W = _KERNEL32.MoveFileExW
    _MOVE_FILE_EX_W.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    _MOVE_FILE_EX_W.restype = ctypes.c_int
else:
    _MOVE_FILE_EX_W = None

_STAGING_LOCK = Lock()
_ACTIVE_STAGING_PATHS: set[Path] = set()

DEFAULT_CONFIG: dict[str, Any] = {
    "language": "en-US",
    "data_path": "./data",
    "window": {"width": 1600, "height": 1000, "x": 0, "y": 0, "fullscreen": False, "on_top": False, "close_action": "ask"},
    "theme": "default",
}


def is_config_staging_path(path: Path) -> bool:
    """Return True if ``path`` is an in-flight atomic config staging file."""
    try:
        resolved = path.resolve()
    except OSError:
        return False
    with _STAGING_LOCK:
        return resolved in _ACTIVE_STAGING_PATHS


def _merge_defaults(defaults: dict[str, Any], loaded: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(defaults)
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_defaults(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _replace_durable(src: Path, dst: Path) -> None:
    if os.name == "nt" and _MOVE_FILE_EX_W is not None:
        flags = _MOVEFILE_REPLACE_EXISTING | _MOVEFILE_WRITE_THROUGH
        if not _MOVE_FILE_EX_W(str(src), str(dst), flags):
            raise ctypes.WinError(ctypes.get_last_error())
        return
    os.replace(src, dst)
    try:
        dir_fd = os.open(str(dst.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError as exc:
        logger.warning("Failed to fsync config directory %s (%s)", dst.parent, type(exc).__name__)


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant not allowed in config: {token}")


def _encode_config_json(data: dict[str, Any]) -> bytes:
    """Serialize and UTF-8 encode config strictly (rejects NaN/Inf and unpaired surrogates)."""
    return json.dumps(data, indent=4, ensure_ascii=False, allow_nan=False).encode("utf-8")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    payload = _encode_config_json(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name).resolve()
            with _STAGING_LOCK:
                _ACTIVE_STAGING_PATHS.add(tmp_path)
            tmp_file.write(payload)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        assert tmp_path is not None
        staged_path = tmp_path
        for attempt in range(10):
            try:
                _replace_durable(staged_path, path)
                tmp_path = None
                with _STAGING_LOCK:
                    _ACTIVE_STAGING_PATHS.discard(staged_path)
                return
            except PermissionError:
                if os.name != "nt" or attempt == 9:
                    raise
                time.sleep(0.01 * (attempt + 1))
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError as exc:
                logger.warning("Failed to remove config staging file %s (%s)", tmp_path.name, type(exc).__name__)
            finally:
                with _STAGING_LOCK:
                    _ACTIVE_STAGING_PATHS.discard(tmp_path)


class Config(Mapping):
    _instance = None
    _lock = Lock()

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            with cls._lock:
                if not cls._instance:
                    instance = super(Config, cls).__new__(cls, *args, **kwargs)
                    instance._initialize()
                    cls._instance = instance
        return cls._instance

    def _initialize(self, config_path: Path | str | None = None):
        self._io_lock = RLock()
        raw_path = Path(config_path if config_path is not None else "./config.json")
        self._dirty = False
        self._save_interval = 5.0
        self._save_timer: threading.Timer | None = None
        self._closed = False

        # Classify the unresolved path via lstat() so dangling symlinks and I/O errors fail closed.
        try:
            entry_stat = raw_path.lstat()
        except FileNotFoundError:
            self.config_path = raw_path.resolve()
            self.config: dict[str, Any] = deepcopy(DEFAULT_CONFIG)
            _atomic_write_json(self.config_path, self.config)
            return

        if stat.S_ISLNK(entry_stat.st_mode) or not stat.S_ISREG(entry_stat.st_mode):
            raise RuntimeError(f"Configuration path is not a readable regular file: {raw_path}")
        self.config_path = raw_path.resolve()
        raw_content = self.config_path.read_text(encoding="utf-8-sig").strip()
        if not raw_content:
            raise ValueError(f"Configuration file is empty: {self.config_path}")
        loaded = json.loads(raw_content, parse_constant=_reject_json_constant)
        if not isinstance(loaded, dict):
            raise ValueError(f"Configuration root must be a JSON object: {self.config_path}")
        merged = _merge_defaults(DEFAULT_CONFIG, loaded)
        # Validate strict JSON + UTF-8 encodability on load so invalid values cannot poison live config.
        _encode_config_json(merged)
        self.config = merged

    def get(self, key, default=None) -> Any:
        keys = key.split(".")
        with self._io_lock:
            value: Any = self.config
            for part in keys:
                if isinstance(value, dict) and part in value:
                    value = value[part]
                else:
                    return default
            return deepcopy(value)

    def save(self, key, value):
        keys = key.split(".")
        with self._io_lock:
            candidate = deepcopy(self.config)
            target: dict[str, Any] = candidate
            for part in keys[:-1]:
                child_config = target.get(part)
                if not isinstance(child_config, dict):
                    child_config = {}
                    target[part] = child_config
                target = child_config
            target[keys[-1]] = deepcopy(value)
            # Validate JSON serializability and UTF-8 encodability before mutating live in-memory config.
            _encode_config_json(candidate)
            self.config = candidate
            self._dirty = True
            if self._closed:
                self._save_to_file_locked()
            elif self._save_timer is None:
                self._start_save_timer_locked()

    def _save_to_file(self):
        with self._io_lock:
            self._save_to_file_locked()

    def _save_to_file_locked(self):
        snapshot = deepcopy(self.config)
        _atomic_write_json(self.config_path, snapshot)
        self._dirty = False

    def _start_save_timer_locked(self, delay: float | None = None):
        interval = self._save_interval if delay is None else delay
        timer = threading.Timer(interval, self._periodic_save)
        timer.daemon = True
        timer.name = "config-save-timer"
        self._save_timer = timer
        timer.start()

    def _periodic_save(self):
        with self._io_lock:
            self._save_timer = None
            if not self._dirty:
                return
            try:
                self._save_to_file_locked()
            except OSError as exc:
                logger.warning("Periodic config save failed (%s); rescheduling", type(exc).__name__)
                if not self._closed:
                    self._start_save_timer_locked(delay=max(1.0, self._save_interval))

    def close(self):
        with self._io_lock:
            self._closed = True
            if self._save_timer is not None:
                self._save_timer.cancel()
                self._save_timer = None
            if self._dirty:
                self._save_to_file_locked()

    @property
    def data_path(self):
        return self.get("data_path", "./data")

    def __getitem__(self, key):
        return self.get(key)

    def __iter__(self):
        with self._io_lock:
            return iter(list(self.config))

    def __len__(self):
        with self._io_lock:
            return len(self.config)


config = Config()


def _flush_config_at_exit() -> None:
    try:
        config.close()
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Failed to flush config on process exit (%s)", type(exc).__name__)


atexit.register(_flush_config_at_exit)
