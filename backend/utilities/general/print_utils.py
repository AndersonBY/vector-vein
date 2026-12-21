# -*- coding: utf-8 -*-
# @Author: Bi Ying
# @Date:   2023-05-15 01:26:36
# @Last Modified by:   Bi Ying
# @Last Modified time: 2024-06-17 15:58:03
from datetime import datetime
import logging
import logging.handlers
from pathlib import Path
import sqlite3
import sys
from threading import Event, Lock, Thread
import time
import uuid

from diskcache import Deque

from utilities.config import Settings, config


_module_logger = logging.getLogger(__name__)
_QUEUE_ERRORS = (OSError, sqlite3.Error, RuntimeError, ValueError)


class MPrint:
    def __init__(self, queue, name: str = ""):
        self.queue = queue
        self.name = name
        self.prefix = f"[{self.name}] " if name else ""

    def __call__(self, *args):
        self.info(*args)

    def _enqueue(self, level: str, *args):
        try:
            self.queue.append((level, self.prefix + " ".join(str(arg) for arg in args)))
        except _QUEUE_ERRORS as exc:
            _module_logger.debug("Log queue append skipped (%s)", type(exc).__name__)

    def debug(self, *args):
        self._enqueue("debug", *args)

    def info(self, *args):
        self._enqueue("info", *args)

    def warning(self, *args):
        self._enqueue("warning", *args)

    def error(self, *args):
        self._enqueue("error", *args)


def _rotate_oversized_log(log_file: Path) -> None:
    if not log_file.exists() or log_file.stat().st_size <= 10 * 1024 * 1024:
        return
    dt_now_str = datetime.now().strftime("%Y-%m-%d")
    target = log_file.with_name(f"{log_file.name}.{dt_now_str}")
    if target.exists():
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        target = log_file.with_name(f"{log_file.name}.{timestamp}.{uuid.uuid4().hex[:6]}")
    try:
        log_file.rename(target)
    except OSError as exc:
        _module_logger.warning("Failed to rotate oversized log file %s (%s)", log_file, type(exc).__name__)


class LogServer:
    _instances: dict[str, "LogServer"] = {}

    def __init__(self, log_path: Path | None = None, *, queue: Deque | None = None):
        if log_path is None:
            _log_path = Path(Settings().get("log_path", "./log"))
            _log_path.mkdir(parents=True, exist_ok=True)
            _rotate_oversized_log(_log_path / "vector-vein.log")
            self.log_queue = queue if queue is not None else log_queue
            self._owns_queue = queue is None
            self.log_id = "default"
            logger_name = "vector-vein"
        else:
            _log_path = Path(log_path)
            _log_path.mkdir(parents=True, exist_ok=True)
            _rotate_oversized_log(_log_path / "vector-vein.log")
            if queue is not None:
                self.log_queue = queue
                self._owns_queue = False
            else:
                self.log_queue = Deque(directory=_log_path / ".log_queue")
                self._owns_queue = True
            self.log_id = str(_log_path)
            logger_name = f"vector-vein.{uuid.uuid4().hex}"

        self.log_path = _log_path
        self.logger = logging.getLogger(logger_name)
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        self._close_handlers()

        formatter = logging.Formatter("%(asctime)s - %(message)s")

        log_handler = logging.handlers.TimedRotatingFileHandler(
            self.log_path / "vector-vein.log",
            when="D",
            interval=1,
            backupCount=20,
            encoding="utf8",
        )
        log_handler.setLevel(logging.DEBUG)
        log_handler.setFormatter(formatter)
        self.logger.addHandler(log_handler)

        if sys.stderr is not None:
            console = logging.StreamHandler(sys.stderr)
            console.setLevel(logging.DEBUG)
            console.setFormatter(formatter)
            self.logger.addHandler(console)

        self.stop_event = Event()
        self._cleanup_lock = Lock()
        self._cleaned_up = False
        self._drain_deadline: float = 0.0
        self.listener_thread = Thread(target=self.log_listener, daemon=True, name=f"log-listener-{self.log_id[:24]}")

        LogServer._instances[self.log_id] = self

    def _cleanup_resources(self) -> None:
        with self._cleanup_lock:
            if self._cleaned_up:
                return
            self._cleaned_up = True
        self._close_handlers()
        if LogServer._instances.get(self.log_id) is self:
            LogServer._instances.pop(self.log_id, None)
        if self._owns_queue:
            try:
                self.log_queue.cache.close()
            except _QUEUE_ERRORS as exc:
                _module_logger.warning("Failed to close log queue cache (%s)", type(exc).__name__)

    def _close_handlers(self) -> None:
        for handler in list(self.logger.handlers):
            self.logger.removeHandler(handler)
            try:
                handler.flush()
            except OSError as exc:
                _module_logger.warning("Failed to flush log handler (%s)", type(exc).__name__)
            try:
                handler.close()
            except OSError as exc:
                _module_logger.warning("Failed to close log handler (%s)", type(exc).__name__)

    def _emit_record(self, level: str, message: str) -> None:
        if level == "debug":
            self.logger.debug(message)
        elif level == "info":
            self.logger.info(message)
        elif level == "warning":
            self.logger.warning(message)
        elif level == "error":
            self.logger.error(message)

    def _drain_once(self) -> str:
        try:
            pop_result = self.log_queue.popleft()
        except IndexError:
            return "empty"
        except _QUEUE_ERRORS as exc:
            _module_logger.warning("Failed to dequeue log record (%s)", type(exc).__name__)
            return "error"
        if not isinstance(pop_result, tuple) or len(pop_result) != 2:
            return "emitted"
        level, message = pop_result
        self._emit_record(str(level), str(message))
        return "emitted"

    def log_listener(self):
        try:
            while not self.stop_event.is_set():
                if self._drain_once() != "emitted":
                    self.stop_event.wait(0.05)
            # Drain all remaining backlog until empty or bounded shutdown deadline expires.
            deadline = self._drain_deadline or (time.monotonic() + 5.0)
            while True:
                status = self._drain_once()
                if status in ("empty", "error"):
                    break
                if time.monotonic() >= deadline:
                    _module_logger.warning("LogServer shutdown drain deadline expired with remaining backlog")
                    break
        finally:
            self._cleanup_resources()

    def start(self):
        if not self.listener_thread.is_alive():
            self.listener_thread.start()

    def stop(self, timeout: float = 5.0):
        self._drain_deadline = time.monotonic() + max(0.5, timeout)
        self.stop_event.set()
        if self.listener_thread.is_alive():
            self.listener_thread.join(timeout=max(0.5, timeout) + 0.5)
        if self.listener_thread.is_alive():
            _module_logger.warning("LogServer listener thread did not exit within timeout; deferring handler close")
            return
        self._cleanup_resources()

    @classmethod
    def get(cls, log_id: str) -> "LogServer | None":
        """
        通过 log_id 获取对应的 LogServer 实例
        Get the corresponding LogServer instance by log_id
        """
        return cls._instances.get(log_id)

    def get_log_content(self, tail: int = 1000):
        """
        获取当前日志文件的内容
        Get the content of the current log file
        """
        if tail <= 0:
            return []
        log_file = self.log_path / "vector-vein.log"
        if log_file.exists():
            with open(log_file, "rb") as f:
                f.seek(0, 2)
                file_size = f.tell()
                chunks: list[bytes] = []
                bytes_read = 0
                newline_count = 0
                while newline_count <= tail and bytes_read < file_size:
                    bytes_to_read = min(4096, file_size - bytes_read)
                    f.seek(-bytes_to_read - bytes_read, 2)
                    chunk = f.read(bytes_to_read)
                    chunks.append(chunk)
                    newline_count += chunk.count(b"\n")
                    bytes_read += bytes_to_read
                raw = b"".join(reversed(chunks))
                text = raw.decode("utf-8", errors="replace")
                lines = text.splitlines()
                if bytes_read < file_size and lines:
                    lines = lines[1:]
                return lines[-tail:][::-1]
        else:
            mprint.error(f"Log file does not exist: {log_file}")
            return []

    @classmethod
    def get_log_content_by_id(cls, log_id: str, tail: int = 1000) -> list[str]:
        """
        通过 log_id 获取对应的日志内容
        Get the content of the log file by log_id
        """
        instance = cls.get(log_id)
        if instance:
            return instance.get_log_content(tail)
        else:
            mprint.error(f"No log server instance found with ID {log_id}")
            return []


log_queue = Deque(directory=Path(config.data_path) / "cache" / "log_queue")

mprint = MPrint(log_queue)


def mprint_with_name(name: str):
    return MPrint(log_queue, name)
