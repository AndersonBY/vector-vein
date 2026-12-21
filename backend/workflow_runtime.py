"""In-process workflow execution runtime built on the Python standard library."""
from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from concurrent.futures import Future, InvalidStateError, ThreadPoolExecutor, wait as wait_futures
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from copy import deepcopy
from functools import wraps
import heapq
import logging
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from typing import Any, Literal, NoReturn
import uuid


logger = logging.getLogger(__name__)

_UNSET = object()

RuntimeState = Literal["NEW", "RUNNING", "DRAINING", "STOPPED"]

_LEGACY_CELERY_DB_SPECS: tuple[tuple[str, dict[str, tuple[frozenset[str], frozenset[str]]], frozenset[str]], ...] = (
    (
        "celerybroker.sqlite",
        {
            "kombu_queue": (frozenset({"id", "name"}), frozenset({"id", "name"})),
            "kombu_message": (
                frozenset({"id", "visible", "timestamp", "payload", "version", "queue_id"}),
                frozenset({"id", "visible", "timestamp", "payload", "version", "queue_id"}),
            ),
        },
        frozenset({"kombu_message", "kombu_queue", "sqlite_sequence"}),
    ),
    (
        "celeryresults.sqlite",
        {
            "celery_taskmeta": (
                frozenset({"id", "task_id", "status", "result"}),
                frozenset(
                    {
                        "id", "task_id", "status", "result", "date_done", "traceback",
                        "children", "name", "args", "kwargs", "worker", "retries", "queue", "stamps",
                    }
                ),
            ),
            "celery_tasksetmeta": (
                frozenset({"id", "taskset_id", "result"}),
                frozenset({"id", "taskset_id", "result", "date_done"}),
            ),
        },
        frozenset({"celery_taskmeta", "celery_tasksetmeta", "sqlite_sequence"}),
    ),
)
_SQLITE_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
_SQLITE_MAGIC = b"SQLite format 3\x00"

_CELERY_DASH_RE = re.compile(
    rb"(?:^(?:\r?\n)?\s*-{5,}\s+celery@|\[20\d\d-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}: (?:INFO|WARNING|ERROR|DEBUG|CRITICAL)/MainProcess\]).*(?:\[Celery Worker\]|celerybroker\.sqlite|celeryresults\.sqlite|vectorvein_tasks|celery\.worker|celery@)",
    re.DOTALL,
)


class RetryScheduled(Exception):
    """Signal that a task step requested a delayed retry within its retry budget."""

    def __init__(
        self,
        *,
        task_name: str,
        retry_args: tuple[Any, ...] | None = None,
        retry_kwargs: dict[str, Any] | None = None,
        countdown: float = 0.0,
        retries: int = 1,
        max_retries: int = 0,
    ):
        super().__init__(f"Retry scheduled for {task_name} in {countdown}s (attempt {retries}/{max_retries})")
        self.task_name = task_name
        self.retry_args = retry_args
        self.retry_kwargs = retry_kwargs
        self.countdown = max(0.0, float(countdown))
        self.retries = retries
        self.max_retries = max_retries


class MaxRetriesExceededError(RuntimeError):
    """Raised when a task exhausts its configured retry limit."""


class DispatchRejectedError(RuntimeError):
    """Raised when the workflow runtime definitively rejects submission before execution."""


class ExecutionContext:
    """Per-step execution frame tracked on the executing thread."""

    __slots__ = ("retries", "continuation_cleared")

    def __init__(self, *, retries: int = 0):
        self.retries = retries
        self.continuation_cleared = False


_context_local = threading.local()


def _context_stack() -> list[ExecutionContext]:
    stack = getattr(_context_local, "stack", None)
    if stack is None:
        stack = []
        _context_local.stack = stack
    return stack


@contextmanager
def execution_context(*, retries: int = 0) -> Generator[ExecutionContext, None, None]:
    stack = _context_stack()
    ctx = ExecutionContext(retries=retries)
    stack.append(ctx)
    try:
        yield ctx
    finally:
        stack.pop()


def current_retries() -> int:
    stack = _context_stack()
    return stack[-1].retries if stack else 0


def clear_current_continuation() -> None:
    stack = _context_stack()
    if stack:
        stack[-1].continuation_cleared = True


def close_thread_db_connection() -> None:
    """Roll back any leaked transaction and close the worker thread's Peewee SQLite connection."""
    models_base = sys.modules.get("models.base")
    if models_base is None:
        return
    database = getattr(models_base, "database", None)
    if database is None:
        return
    try:
        if database.is_closed():
            return
        in_tx = getattr(database, "in_transaction", None)
        if callable(in_tx) and in_tx():
            logger.error("Worker thread exited with an active database transaction; rolling back before closing")
            for _ in range(16):
                if not in_tx():
                    break
                try:
                    database.rollback()
                except Exception as exc:
                    logger.error("Failed rolling back leaked worker transaction (%s)", type(exc).__name__)
                    break
            # Clear Peewee transaction depth state if a context manager leaked.
            state = getattr(database, "_state", None)
            if state is not None and getattr(state, "transactions", None):
                state.transactions.clear()
        database.close()
    except Exception as exc:
        logger.warning("Failed to close worker thread database connection (%s)", type(exc).__name__)


class DispatchReceipt:
    """Admission receipt for remotely dispatched workflows (e.g. via desktop workflow bridge)."""

    def __init__(self, *, task_id: str, status: str = "queued"):
        self.id = task_id
        self.status = status
        self.remote = True

    def done(self) -> bool:
        return False

    def get(self, timeout: float | None = None, propagate: bool = True) -> NoReturn:
        raise RuntimeError(
            "Remote workflow dispatch returns a receipt, not a local future; poll WorkflowRunRecord for status"
        )


class TaskHandle:
    """Handle for a locally dispatched or completed in-process task or chain."""

    def __init__(self, *, task_id: str | None = None, future: Future[Any] | None = None):
        self.id = task_id or uuid.uuid4().hex
        self.remote = False
        self._future: Future[Any] = future if future is not None else Future()

    def set_result(self, value: Any) -> None:
        try:
            self._future.set_result(value)
        except InvalidStateError:
            logger.debug("Ignored duplicate result settlement for task %s", self.id)

    def set_exception(self, exc: BaseException) -> None:
        try:
            self._future.set_exception(exc)
        except InvalidStateError:
            logger.debug("Ignored duplicate exception settlement for task %s", self.id)

    def add_done_callback(self, fn: Callable[[Future[Any]], None]) -> None:
        self._future.add_done_callback(fn)

    def done(self) -> bool:
        return self._future.done()

    def get(self, timeout: float | None = None, propagate: bool = True) -> Any:
        try:
            return self._future.result(timeout=timeout)
        except BaseException as exc:
            if propagate:
                raise
            return exc


class TaskSignature:
    """Deferred task invocation used to compose sequential workflow chains."""

    def __init__(
        self,
        target: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: dict[str, Any] | None = None,
        *,
        immutable: bool = False,
    ):
        self.target = target
        self.args = args
        self.kwargs = dict(kwargs) if kwargs else {}
        self.immutable = immutable

    def resolve(self, previous_result: Any = _UNSET) -> tuple[tuple[Any, ...], dict[str, Any]]:
        if self.immutable or previous_result is _UNSET:
            return self.args, dict(self.kwargs)
        return (previous_result, *self.args), dict(self.kwargs)

    def snapshot(self) -> TaskSignature:
        return TaskSignature(
            self.target,
            args=deepcopy(self.args),
            kwargs=deepcopy(self.kwargs),
            immutable=self.immutable,
        )

    def invoke_direct(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        return self.target(*args, **kwargs)


class _TaskRequest:
    @property
    def retries(self) -> int:
        return current_retries()


class TaskCallContext:
    """Bound context passed as ``self`` to tasks registered with ``bind=True``."""

    def __init__(self, task_name: str, max_retries: int):
        self.task_name = task_name
        self.max_retries = max_retries
        self.request = _TaskRequest()

    def retry(
        self,
        *,
        args: tuple[Any, ...] | None = None,
        kwargs: dict[str, Any] | None = None,
        countdown: float = 0.0,
        max_retries: int | None = None,
    ) -> NoReturn:
        limit = self.max_retries if max_retries is None else max_retries
        retries = current_retries()
        if retries >= limit:
            raise MaxRetriesExceededError(f"Task {self.task_name} exceeded max retries ({limit})")
        raise RetryScheduled(
            task_name=self.task_name,
            retry_args=args,
            retry_kwargs=kwargs,
            countdown=countdown,
            retries=retries + 1,
            max_retries=limit,
        )


class RuntimeTask:
    """Executable task managed by :class:`WorkflowRuntime`."""

    def __init__(
        self,
        runtime: WorkflowRuntime,
        func: Callable[..., Any],
        *,
        name: str,
        bind: bool = False,
        max_retries: int = 3,
    ):
        self.runtime = runtime
        self.func = func
        self.name = name
        self.bind = bind
        self.max_retries = max_retries
        self._dispatcher: Callable[..., TaskHandle | DispatchReceipt] | None = None
        self.__name__ = getattr(func, "__name__", name)
        self.__doc__ = getattr(func, "__doc__", None)
        self.__module__ = getattr(func, "__module__", __name__)

    def _invoke(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        if self.bind:
            ctx = TaskCallContext(self.name, self.max_retries)
            return self.func(ctx, *args, **kwargs)
        return self.func(*args, **kwargs)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._invoke(args, kwargs)

    def run(self, *args: Any, **kwargs: Any) -> Any:
        """Execute synchronously, honoring retries inline until completion or exhaustion."""
        call_args = args
        call_kwargs = kwargs
        retries = 0
        while True:
            with execution_context(retries=retries) as ctx:
                try:
                    return self._invoke(call_args, call_kwargs)
                except RetryScheduled as retry_exc:
                    if ctx.continuation_cleared:
                        return None
                    if retry_exc.retry_args is not None:
                        call_args = retry_exc.retry_args
                    if retry_exc.retry_kwargs is not None:
                        call_kwargs = retry_exc.retry_kwargs
                    retries = retry_exc.retries

    def dispatch_local(
        self,
        *args: Any,
        countdown: float = 0.0,
        task_id: str | None = None,
        **kwargs: Any,
    ) -> TaskHandle:
        """Dispatch execution onto this process's :class:`WorkflowRuntime`."""
        return self.runtime.submit_runtime_task(self, args, kwargs, countdown=countdown, task_id=task_id)

    def set_dispatcher(self, dispatcher: Callable[..., TaskHandle | DispatchReceipt] | None) -> None:
        self._dispatcher = dispatcher

    def delay(self, *args: Any, **kwargs: Any) -> TaskHandle | DispatchReceipt:
        if self._dispatcher is not None:
            return self._dispatcher(*args, **kwargs)
        return self.dispatch_local(*args, **kwargs)

    def apply_async(
        self,
        args: tuple[Any, ...] = (),
        kwargs: dict[str, Any] | None = None,
        countdown: float = 0.0,
    ) -> TaskHandle | DispatchReceipt:
        call_kwargs = dict(kwargs) if kwargs else {}
        if self._dispatcher is not None and countdown <= 0:
            return self._dispatcher(*args, **call_kwargs)
        if self._dispatcher is not None and countdown > 0:
            raise ValueError("Delayed apply_async is not supported on a custom dispatcher")
        return self.dispatch_local(*args, countdown=countdown, **call_kwargs)

    def s(self, *args: Any, **kwargs: Any) -> TaskSignature:
        return TaskSignature(self, args=args, kwargs=kwargs, immutable=False)

    def si(self, *args: Any, **kwargs: Any) -> TaskSignature:
        return TaskSignature(self, args=args, kwargs=kwargs, immutable=True)


class _DelayScheduler:
    """Single-thread heap scheduler for delayed workflow retries within one runtime generation."""

    def __init__(self, name: str):
        self._name = name
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._heap: list[tuple[float, int, Callable[[], None], Callable[[], None] | None]] = []
        self._seq = 0
        self._stopped = False
        self._thread: threading.Thread | None = None

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._heap)

    def schedule(
        self,
        delay_seconds: float,
        callback: Callable[[], None],
        *,
        on_cancel: Callable[[], None] | None = None,
    ) -> bool:
        deadline = time.monotonic() + max(0.0, float(delay_seconds))
        with self._cond:
            if self._stopped:
                return False
            self._seq += 1
            heapq.heappush(self._heap, (deadline, self._seq, callback, on_cancel))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name=self._name)
                self._thread.start()
            self._cond.notify()
            return True

    def stop_and_take_cancels(self) -> tuple[list[Callable[[], None]], threading.Thread | None]:
        """Stop accepting new delays and return pending cancel callbacks and the scheduler thread."""
        with self._cond:
            self._stopped = True
            pending = self._heap
            self._heap = []
            self._cond.notify_all()
            thread = self._thread
        cancels = [on_cancel for _, _, _, on_cancel in pending if on_cancel is not None]
        return cancels, thread

    def cancel_all(self, *, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        cancels, thread = self.stop_and_take_cancels()
        for on_cancel in cancels:
            try:
                on_cancel()
            except Exception as exc:
                logger.warning("Delayed task cancel callback failed (%s)", type(exc).__name__)
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            remaining = max(0.0, deadline - time.monotonic())
            if remaining > 0:
                thread.join(timeout=remaining)
            return not thread.is_alive()
        return True

    def _run(self) -> None:
        while True:
            callback: Callable[[], None] | None = None
            with self._cond:
                while not self._stopped and not self._heap:
                    self._cond.wait()
                if self._stopped:
                    return
                deadline = self._heap[0][0]
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    self._cond.wait(timeout=remaining)
                    continue
                _, _, callback, _ = heapq.heappop(self._heap)
            if callback is not None:
                try:
                    callback()
                except Exception as exc:
                    logger.warning("Scheduled workflow callback failed (%s)", type(exc).__name__)


class _RuntimeGeneration:
    """Isolated execution generation so restarted runtimes never run stale continuations."""

    def __init__(self, generation_id: int, max_workers: int, max_node_workers: int):
        self.generation_id = generation_id
        self.stop_event = threading.Event()
        self.executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix=f"workflow-worker-g{generation_id}",
        )
        self.node_executor = ThreadPoolExecutor(
            max_workers=max_node_workers,
            thread_name_prefix=f"workflow-node-g{generation_id}",
        )
        self.scheduler = _DelayScheduler(name=f"workflow-delay-g{generation_id}")
        # Strict lock hierarchy prevents ABBA deadlock with ThreadPoolExecutor._shutdown_lock:
        # _submit_lock -> executor._shutdown_lock -> _active_lock (callbacks only touch _active_lock).
        self._submit_lock = threading.Lock()
        self._active_lock = threading.Lock()
        self.active_futures: set[Future[Any]] = set()
        self._shutdown_lock = threading.Lock()
        self._shutdown_started = False
        self._executors_shutdown_done = threading.Event()
        self._cancel_done = threading.Event()
        self._cancel_thread: threading.Thread | None = None
        self._deferred_cancels: list[Callable[[], None]] = []

    @property
    def is_stopping(self) -> bool:
        return self.stop_event.is_set()

    def mark_stopping(self) -> None:
        with self._submit_lock:
            self.stop_event.set()

    def is_drained(self) -> bool:
        return (
            self._executors_shutdown_done.is_set()
            and self._cancel_done.is_set()
            and self.active_count() == 0
            and self.scheduler.pending_count == 0
        )

    def active_count(self) -> int:
        with self._active_lock:
            return len(self.active_futures)

    def submit(
        self,
        fn: Callable[[], Any],
        *,
        on_cancel: Callable[[], None] | None = None,
        use_node_pool: bool = False,
    ) -> Future[Any]:
        def _worker() -> Any:
            if self.stop_event.is_set():
                if on_cancel is not None:
                    on_cancel()
                raise DispatchRejectedError("Workflow runtime is stopping")
            try:
                return fn()
            finally:
                close_thread_db_connection()

        def _done(completed: Future[Any]) -> None:
            run_now = False
            with self._active_lock:
                self.active_futures.discard(completed)
                if completed.cancelled() and on_cancel is not None:
                    if self._shutdown_started:
                        self._deferred_cancels.append(on_cancel)
                    else:
                        run_now = True
            if run_now and on_cancel is not None:
                try:
                    on_cancel()
                except Exception as exc:
                    logger.warning("Cancelled task callback failed (%s)", type(exc).__name__)

        with self._submit_lock:
            if self.stop_event.is_set():
                raise DispatchRejectedError("Workflow runtime is stopping")
            pool = self.node_executor if use_node_pool else self.executor
            future = pool.submit(_worker)
            with self._active_lock:
                self.active_futures.add(future)
            future.add_done_callback(_done)
        return future

    def _begin_shutdown_once(self) -> None:
        with self._shutdown_lock:
            if self._shutdown_started:
                return
            with self._active_lock:
                self._shutdown_started = True

        # Fence new submissions and scheduler firings synchronously (O(1), non-blocking).
        self.mark_stopping()
        sched_cancels, sched_thread = self.scheduler.stop_and_take_cancels()

        def _run_cancellations() -> None:
            try:
                # Run executor cancellation on this dedicated thread so blocking external done-callbacks
                # never blow past stop(timeout) and reentrant stop() hits the self-thread guard safely.
                self.executor.shutdown(wait=False, cancel_futures=True)
                self.node_executor.shutdown(wait=False, cancel_futures=True)
                self._executors_shutdown_done.set()
                if sched_thread is not None and sched_thread.is_alive() and sched_thread is not threading.current_thread():
                    sched_thread.join()
                with self._active_lock:
                    exec_cancels = self._deferred_cancels
                    self._deferred_cancels = []
                pending = [*sched_cancels, *exec_cancels]
                while True:
                    for cb in pending:
                        try:
                            cb()
                        except Exception as exc:
                            logger.warning("Cancelled task callback failed (%s)", type(exc).__name__)
                    with self._active_lock:
                        if not self._deferred_cancels:
                            break
                        pending = self._deferred_cancels
                        self._deferred_cancels = []
            finally:
                self._executors_shutdown_done.set()
                self._cancel_done.set()

        cancel_thread = threading.Thread(
            target=_run_cancellations,
            daemon=True,
            name=f"workflow-cancel-g{self.generation_id}",
        )
        with self._shutdown_lock:
            self._cancel_thread = cancel_thread
        cancel_thread.start()

    def shutdown(self, timeout: float) -> bool:
        # Establish overall budget at entry so cancellation callbacks and worker draining share it.
        deadline = time.monotonic() + max(0.0, timeout)
        self._begin_shutdown_once()

        # Avoid self-joining if a cancellation callback re-entrantly invokes runtime.stop().
        with self._shutdown_lock:
            cancel_thread = self._cancel_thread
        if cancel_thread is threading.current_thread():
            return False

        while True:
            if not self._cancel_done.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cancel_done.wait(timeout=min(0.05, remaining))
                continue
            with self._active_lock:
                pending = list(self.active_futures)
            if not pending:
                return self.is_drained()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            not_done = [future for future in pending if not future.done()]
            if not_done:
                wait_futures(not_done, timeout=min(0.05, remaining))
            else:
                time.sleep(min(0.005, remaining))


class WorkflowRuntime:
    """Single-process ThreadPoolExecutor + heap-scheduler runtime for desktop workflows."""

    def __init__(self, max_workers: int = 4, max_node_workers: int | None = None):
        self._lock = threading.RLock()
        self._max_workers = max(1, max_workers)
        self._max_node_workers = max(4, max_node_workers) if max_node_workers is not None else max(4, self._max_workers * 2)
        self._state: RuntimeState = "NEW"
        self._generation_counter = 0
        self._generation: _RuntimeGeneration | None = None
        self._draining_generation: _RuntimeGeneration | None = None
        self._eager = False
        self._eager_propagates = True
        self._eager_var: ContextVar[tuple[bool, bool] | None] = ContextVar(
            f"workflow_runtime_eager_{id(self)}",
            default=None,
        )
        self._tasks: dict[str, RuntimeTask] = {}

    @property
    def state(self) -> RuntimeState:
        with self._lock:
            self._reconcile_draining_locked()
            return self._state

    @property
    def max_workers(self) -> int:
        with self._lock:
            return self._max_workers

    @property
    def eager(self) -> bool:
        scoped = self._eager_var.get()
        if scoped is not None:
            return scoped[0]
        with self._lock:
            return self._eager

    @property
    def eager_propagates(self) -> bool:
        scoped = self._eager_var.get()
        if scoped is not None:
            return scoped[1]
        with self._lock:
            return self._eager_propagates

    @property
    def is_running(self) -> bool:
        with self._lock:
            self._reconcile_draining_locked()
            return self._state == "RUNNING" and self._generation is not None

    @property
    def is_stopping(self) -> bool:
        with self._lock:
            self._reconcile_draining_locked()
            return self._state in ("DRAINING", "STOPPED")

    @property
    def pending_retry_count(self) -> int:
        with self._lock:
            gen = self._generation
        return gen.scheduler.pending_count if gen is not None else 0

    @property
    def tasks(self) -> dict[str, RuntimeTask]:
        with self._lock:
            return dict(self._tasks)

    def _reconcile_draining_locked(self) -> None:
        if self._state == "DRAINING" and self._draining_generation is not None:
            if self._draining_generation.is_drained():
                self._draining_generation = None
                self._state = "STOPPED"

    def configure(
        self,
        *,
        eager: bool | None = None,
        eager_propagates: bool | None = None,
        max_workers: int | None = None,
    ) -> None:
        with self._lock:
            if eager is not None:
                self._eager = bool(eager)
            if eager_propagates is not None:
                self._eager_propagates = bool(eager_propagates)
            if max_workers is not None:
                self._max_workers = max(1, int(max_workers))
                self._max_node_workers = max(4, self._max_workers * 2)

    @contextmanager
    def eager_mode(self, *, propagates: bool = True) -> Generator[None, None, None]:
        """Enable synchronous execution strictly within the current execution context."""
        token = self._eager_var.set((True, bool(propagates)))
        try:
            yield
        finally:
            self._eager_var.reset(token)

    def register(self, name: str, task_obj: RuntimeTask) -> None:
        with self._lock:
            self._tasks[name] = task_obj

    def task(
        self,
        func: Callable[..., Any] | None = None,
        *,
        name: str | None = None,
        bind: bool = False,
        max_retries: int = 3,
    ) -> Any:
        def decorator(fn: Callable[..., Any]) -> RuntimeTask:
            task_name = name or f"{fn.__module__}.{getattr(fn, '__name__', fn.__class__.__name__)}"
            wrapped = RuntimeTask(self, fn, name=task_name, bind=bind, max_retries=max_retries)
            self.register(task_name, wrapped)
            return wrapped

        if func is not None:
            return decorator(func)
        return decorator

    def start(self, *, max_workers: int | None = None) -> None:
        with self._lock:
            self._reconcile_draining_locked()
            if self._state == "DRAINING":
                raise RuntimeError("Cannot restart workflow runtime while previous generation is still draining")
            if max_workers is not None:
                self._max_workers = max(1, int(max_workers))
                self._max_node_workers = max(4, self._max_workers * 2)
            if self._state == "RUNNING" and self._generation is not None:
                return
            self._generation_counter += 1
            self._generation = _RuntimeGeneration(
                self._generation_counter,
                self._max_workers,
                self._max_node_workers,
            )
            self._state = "RUNNING"
            logger.info(
                "Workflow runtime started (generation=%d max_workers=%d max_node_workers=%d)",
                self._generation_counter,
                self._max_workers,
                self._max_node_workers,
            )

    def stop(self, *, timeout: float = 5.0) -> bool:
        with self._lock:
            self._reconcile_draining_locked()
            gen = self._generation or self._draining_generation
            if gen is None:
                self._state = "STOPPED"
                return True
            # Fence the retiring generation before releasing _lock so start() cannot race with it.
            gen.mark_stopping()
            self._generation = None
            self._draining_generation = gen
            self._state = "DRAINING"

        drained = gen.shutdown(timeout=timeout)
        with self._lock:
            if drained and self._draining_generation is gen and gen.is_drained():
                self._draining_generation = None
                self._state = "STOPPED"
        if drained:
            logger.info("Workflow runtime stopped cleanly (generation=%d)", gen.generation_id)
        else:
            logger.warning(
                "Workflow runtime shutdown timed out with %d active task(s) (generation=%d)",
                gen.active_count(),
                gen.generation_id,
            )
        return drained

    def _ensure_generation_locked(self) -> _RuntimeGeneration:
        self._reconcile_draining_locked()
        if self._state in ("DRAINING", "STOPPED"):
            raise DispatchRejectedError("Workflow runtime is stopping")
        if self._generation is None:
            self._generation_counter += 1
            self._generation = _RuntimeGeneration(
                self._generation_counter,
                self._max_workers,
                self._max_node_workers,
            )
            self._state = "RUNNING"
        return self._generation

    def submit_callable(
        self,
        fn: Callable[[], Any],
        *,
        on_cancel: Callable[[], None] | None = None,
    ) -> Future[Any]:
        with self._lock:
            gen = self._ensure_generation_locked()
        return gen.submit(fn, on_cancel=on_cancel)

    def run_node_batch(self, worker_fn: Callable[[Any], Any], items: Sequence[Any]) -> list[tuple[Any, Any, BaseException | None]]:
        """Execute parallel workflow-layer nodes on a bounded node pool and collect every outcome."""
        if not items:
            return []

        if self.eager:
            # Bounded pool for eager/CLI execution, propagating each caller's ContextVar scope.
            pool_size = min(max(1, len(items)), self._max_node_workers)
            outcomes: list[tuple[Any, Any, BaseException | None]] = []
            with ThreadPoolExecutor(max_workers=pool_size, thread_name_prefix="workflow-batch") as pool:
                submitted: list[tuple[Any, Future[Any]]] = []

                def _wrapped(current: Any, ctx) -> Any:
                    try:
                        return ctx.run(worker_fn, current)
                    finally:
                        close_thread_db_connection()

                for item in items:
                    submitted.append((item, pool.submit(_wrapped, item, copy_context())))
                for item, future in submitted:
                    try:
                        outcomes.append((item, future.result(), None))
                    except BaseException as exc:
                        outcomes.append((item, None, exc))
            return outcomes

        with self._lock:
            gen = self._ensure_generation_locked()

        futures: list[tuple[Any, Future[Any] | None, BaseException | None]] = []
        submit_error: RuntimeError | None = None
        for item in items:
            if submit_error is not None:
                futures.append((item, None, submit_error))
                continue
            try:
                futures.append((item, gen.submit(lambda current=item: worker_fn(current), use_node_pool=True), None))
            except RuntimeError as exc:
                if not futures:
                    raise
                submit_error = exc
                futures.append((item, None, exc))
        outcomes = []
        for item, future, pre_exc in futures:
            if pre_exc is not None or future is None:
                outcomes.append((item, None, pre_exc or RuntimeError("Workflow runtime is stopping")))
                continue
            try:
                outcomes.append((item, future.result(), None))
            except BaseException as exc:
                outcomes.append((item, None, exc))
        return outcomes

    def submit_runtime_task(
        self,
        runtime_task: RuntimeTask,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        *,
        countdown: float = 0.0,
        task_id: str | None = None,
    ) -> TaskHandle:
        if self.eager:
            handle = TaskHandle(task_id=task_id)
            try:
                result = runtime_task.run(*args, **kwargs)
                handle.set_result(result)
            except BaseException as exc:
                handle.set_exception(exc)
                if self.eager_propagates:
                    raise
            return handle

        # Snapshot mutable payloads at the async submission boundary (restores serialization isolation).
        isolated_args = deepcopy(args)
        isolated_kwargs = deepcopy(kwargs)
        handle = TaskHandle(task_id=task_id)
        with self._lock:
            gen = self._ensure_generation_locked()

        def _cancel_handle(reason: str = "Workflow task cancelled during runtime shutdown") -> None:
            handle.set_exception(RuntimeError(reason))

        def _dispatch_attempt(
            call_args: tuple[Any, ...],
            call_kwargs: dict[str, Any],
            retries: int,
            *,
            raise_on_stop: bool = False,
        ) -> None:
            if gen.is_stopping:
                if raise_on_stop:
                    raise DispatchRejectedError("Workflow runtime is stopping")
                _cancel_handle("Workflow runtime stopped before dispatch")
                return

            def _run_attempt() -> None:
                if gen.is_stopping:
                    _cancel_handle("Workflow runtime stopped before execution")
                    return
                with execution_context(retries=retries) as ctx:
                    try:
                        result = runtime_task._invoke(call_args, call_kwargs)
                    except RetryScheduled as retry_exc:
                        if ctx.continuation_cleared:
                            handle.set_result(None)
                            return
                        if gen.is_stopping:
                            _cancel_handle("Workflow runtime stopped before retry")
                            return
                        next_args = call_args if retry_exc.retry_args is None else retry_exc.retry_args
                        next_kwargs = call_kwargs if retry_exc.retry_kwargs is None else retry_exc.retry_kwargs
                        next_retries = retry_exc.retries
                        scheduled = gen.scheduler.schedule(
                            retry_exc.countdown,
                            lambda a=next_args, kw=next_kwargs, r=next_retries: _dispatch_attempt(a, kw, r),
                            on_cancel=lambda: _cancel_handle("Workflow runtime stopped before retry"),
                        )
                        if not scheduled:
                            _cancel_handle("Workflow runtime stopped before retry")
                        return
                    except BaseException as exc:
                        logger.warning("Task %s failed (%s)", runtime_task.name, type(exc).__name__)
                        handle.set_exception(exc)
                        return
                handle.set_result(result)

            try:
                gen.submit(_run_attempt, on_cancel=_cancel_handle)
            except RuntimeError as exc:
                if raise_on_stop:
                    raise
                handle.set_exception(exc)

        if countdown > 0:
            if not gen.scheduler.schedule(
                countdown,
                lambda: _dispatch_attempt(isolated_args, isolated_kwargs, 0),
                on_cancel=lambda: _cancel_handle("Workflow runtime stopped before dispatch"),
            ):
                raise DispatchRejectedError("Workflow runtime is stopping")
        else:
            _dispatch_attempt(isolated_args, isolated_kwargs, 0, raise_on_stop=True)
        return handle

    def execute_chain(self, steps: tuple[TaskSignature, ...], initial_data: Any) -> TaskHandle:
        """Execute a sequential chain of TaskSignatures (synchronously in eager mode, non-blocking in async mode)."""
        if self.eager:
            return self._execute_chain_eager(steps, initial_data)
        return self._execute_chain_async(steps, initial_data)

    def _execute_chain_eager(self, steps: tuple[TaskSignature, ...], initial_data: Any) -> TaskHandle:
        handle = TaskHandle()
        current = initial_data
        try:
            for step in steps:
                call_args, call_kwargs = step.resolve(current)
                retries = 0
                while True:
                    with execution_context(retries=retries) as ctx:
                        try:
                            current = step.invoke_direct(call_args, call_kwargs)
                        except RetryScheduled as retry_exc:
                            if ctx.continuation_cleared:
                                handle.set_result(current)
                                return handle
                            if retry_exc.retry_args is not None:
                                call_args = retry_exc.retry_args
                            if retry_exc.retry_kwargs is not None:
                                call_kwargs = retry_exc.retry_kwargs
                            retries = retry_exc.retries
                            continue
                        if ctx.continuation_cleared:
                            handle.set_result(current)
                            return handle
                        break
            handle.set_result(current)
        except BaseException as exc:
            handle.set_exception(exc)
            if self.eager_propagates:
                raise
        return handle

    def _execute_chain_async(self, steps: tuple[TaskSignature, ...], initial_data: Any) -> TaskHandle:
        isolated_steps = tuple(step.snapshot() for step in steps)
        isolated_initial = deepcopy(initial_data)
        handle = TaskHandle()
        with self._lock:
            gen = self._ensure_generation_locked()

        def _cancel_handle(reason: str = "Workflow chain cancelled during runtime shutdown") -> None:
            handle.set_exception(RuntimeError(reason))

        def _submit_from(
            start_index: int,
            current_value: Any,
            *,
            resolved_call: tuple[tuple[Any, ...], dict[str, Any]] | None = None,
            initial_retries: int = 0,
            raise_on_stop: bool = False,
        ) -> None:
            if gen.is_stopping:
                if raise_on_stop:
                    raise DispatchRejectedError("Workflow runtime is stopping")
                _cancel_handle("Workflow runtime stopped before chain continuation")
                return

            def _run_segment() -> None:
                value = current_value
                step_call = resolved_call
                retries = initial_retries
                index = start_index
                while index < len(isolated_steps):
                    if gen.is_stopping:
                        _cancel_handle("Workflow runtime stopped before chain completion")
                        return
                    step = isolated_steps[index]
                    if step_call is None:
                        call_args, call_kwargs = step.resolve(value)
                    else:
                        call_args, call_kwargs = step_call
                    with execution_context(retries=retries) as ctx:
                        try:
                            value = step.invoke_direct(call_args, call_kwargs)
                        except RetryScheduled as retry_exc:
                            if ctx.continuation_cleared:
                                handle.set_result(value)
                                return
                            if gen.is_stopping:
                                _cancel_handle("Workflow runtime stopped before retry")
                                return
                            next_args = call_args if retry_exc.retry_args is None else retry_exc.retry_args
                            next_kwargs = call_kwargs if retry_exc.retry_kwargs is None else retry_exc.retry_kwargs
                            next_retries = retry_exc.retries
                            scheduled = gen.scheduler.schedule(
                                retry_exc.countdown,
                                lambda idx=index, val=value, call=(next_args, next_kwargs), r=next_retries: _submit_from(
                                    idx, val, resolved_call=call, initial_retries=r
                                ),
                                on_cancel=lambda: _cancel_handle("Workflow runtime stopped before retry"),
                            )
                            if not scheduled:
                                _cancel_handle("Workflow runtime stopped before retry")
                            return
                        except BaseException as exc:
                            logger.warning("Workflow chain step %d failed (%s)", index, type(exc).__name__)
                            handle.set_exception(exc)
                            return
                        if ctx.continuation_cleared:
                            handle.set_result(value)
                            return
                    step_call = None
                    retries = 0
                    index += 1
                handle.set_result(value)

            try:
                gen.submit(_run_segment, on_cancel=_cancel_handle)
            except RuntimeError as exc:
                if raise_on_stop:
                    raise
                handle.set_exception(exc)

        _submit_from(0, isolated_initial, raise_on_stop=True)
        return handle


def timer(func: Callable[..., Any]) -> Callable[..., Any]:
    """Performance timing decorator for runtime tasks."""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start_time = time.monotonic()
        result = func(*args, **kwargs)
        elapsed = time.monotonic() - start_time
        logger.info("Task %s completed in %.2fs", getattr(func, "__name__", "task"), elapsed)
        return result

    return wrapper


def _is_verified_legacy_celery_sqlite(
    path: Path,
    table_column_specs: dict[str, tuple[frozenset[str], frozenset[str]]],
    allowed_tables: frozenset[str],
) -> bool:
    try:
        with path.open("rb") as fh:
            header = fh.read(len(_SQLITE_MAGIC))
        if header != _SQLITE_MAGIC:
            return False
        has_sidecars = any(
            (path.parent / (path.name + suffix)).exists()
            for suffix in _SQLITE_SIDECAR_SUFFIXES
        )
        # When WAL/journal sidecars exist, inspect in standard read-only mode so uncheckpointed
        # schema changes in WAL are visible; use immutable mode only when no sidecars exist.
        uri = f"{path.resolve().as_uri()}?mode=ro" + ("" if has_sidecars else "&immutable=1")
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                if isinstance(row[0], str)
            }
            # Require positive legacy Celery/Kombu schema evidence and reject unexpected extra columns.
            matched_tables = tables & set(table_column_specs)
            if not matched_tables or not tables.issubset(allowed_tables):
                return False
            for table_name in matched_tables:
                required_cols, allowed_cols = table_column_specs[table_name]
                cols = {
                    row[1]
                    for row in conn.execute(f'PRAGMA table_xinfo("{table_name}")').fetchall()
                    if isinstance(row[1], str)
                }
                if not required_cols.issubset(cols) or not cols.issubset(allowed_cols):
                    return False
            return True
        finally:
            conn.close()
    except (OSError, sqlite3.Error) as exc:
        logger.warning("Skipping legacy Celery artifact inspection for %s (%s)", path.name, type(exc).__name__)
        return False


def cleanup_legacy_celery_artifacts(data_path: Path | str, app_root: Path | str | None = None) -> list[Path]:
    """Remove verified leftover Celery SQLite broker/result files and Celery-generated '-' log files."""
    removed: list[Path] = []
    data_dir = Path(data_path)
    if data_dir.is_dir():
        for filename, table_column_specs, allowed_tables in _LEGACY_CELERY_DB_SPECS:
            candidate = data_dir / filename
            if candidate.is_symlink() or not candidate.is_file():
                continue
            if not _is_verified_legacy_celery_sqlite(candidate, table_column_specs, allowed_tables):
                continue
            try:
                candidate.unlink()
            except OSError as exc:
                # Never delete sidecars if the main database could not be unlinked (e.g. still in use).
                logger.warning("Failed to remove legacy Celery artifact %s (%s)", candidate.name, type(exc).__name__)
                continue
            removed.append(candidate)
            for suffix in _SQLITE_SIDECAR_SUFFIXES:
                sidecar = data_dir / (filename + suffix)
                if sidecar.is_symlink() or not sidecar.is_file():
                    continue
                try:
                    sidecar.unlink()
                    removed.append(sidecar)
                except OSError as exc:
                    logger.warning("Failed to remove legacy Celery sidecar %s (%s)", sidecar.name, type(exc).__name__)

    if app_root is not None:
        dash_file = Path(app_root) / "-"
        if not dash_file.is_symlink() and dash_file.is_file():
            try:
                with dash_file.open("rb") as fh:
                    head = fh.read(4096)
            except OSError as exc:
                logger.warning("Failed to inspect legacy '-' file (%s)", type(exc).__name__)
            else:
                if _CELERY_DASH_RE.match(head):
                    try:
                        dash_file.unlink()
                        removed.append(dash_file)
                    except OSError as exc:
                        logger.warning("Failed to remove legacy Celery '-' file (%s)", type(exc).__name__)
    return removed


workflow_runtime = WorkflowRuntime(max_workers=4)
