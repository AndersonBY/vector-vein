# -*- coding: utf-8 -*-
# @Author: Bi Ying
# @Date:   2023-04-13 15:43:01
# @Last Modified by:   Bi Ying
# @Last Modified time: 2025-08-05
import time
from importlib import import_module
from functools import wraps
from typing import Callable, TypeVar, Optional, overload, Any, Union

from workflow_runtime import (
    MaxRetriesExceededError,
    RetryScheduled,
    TaskHandle,
    TaskSignature,
    current_retries,
    workflow_runtime,
)
from utilities.workflow import Workflow
from utilities.general import mprint_with_name
from utilities.workflow_errors import WorkflowExecutionError, add_failure, node_failure
from utilities.workflow_timeline import update_timeline
from utilities.workflow_stopping import guarded_execution, stop_requested, request_stop, WorkflowStopped
from utilities.workflow_feedback import WorkflowPaused, request_pause, pause_requested


mprint = mprint_with_name(name="Workflow Task Server")


F = TypeVar("F", bound=Callable[..., Any])


def _callable_name(func: Callable[..., object]) -> str:
    name = getattr(func, "__name__", None)
    if isinstance(name, str) and name:
        return name
    return func.__class__.__name__


class TaskError(Exception):
    def __init__(self, message, task_name):
        super().__init__(message)
        self.task_name = task_name


class TaskRetry(Exception):
    def __init__(self, func_name: str, task: dict, retry_delay: int):
        super().__init__("Task needs to be retried")
        self.func_name = func_name
        self.task = task  # 任务数据
        self.retry_delay = retry_delay  # 重试延迟时间（秒）


class Task:
    """Workflow node task wrapper registered on the in-process workflow runtime."""

    def __init__(self, func: Callable, max_retries: int = 300, retry_delay: int = 1):
        self.func: Callable = func
        self.func_name: str = _callable_name(func)
        self.max_retries: int = max_retries
        self.retry_delay: int = retry_delay

        module_name = func.__module__.split(".")[-1] if hasattr(func, "__module__") else "unknown"
        callable_name = _callable_name(func)
        task_name = f"tasks.{module_name}.{callable_name}"
        self.name: str = task_name

        # Wrap original function to always report node status after execution
        @guarded_execution
        def _wrapped(*args, **kwargs):
            from utilities.workflow import Workflow

            workflow_data = kwargs.get("workflow_data")
            if workflow_data is None and args and isinstance(args[0], dict):
                workflow_data = args[0]

            node_id = kwargs.get("node_id")
            if node_id is None and len(args) >= 2 and isinstance(args[1], str):
                node_id = args[1]

            if workflow_data is not None and node_id and node_id in workflow_data.get("skipped_nodes", []):
                update_timeline(workflow_data, node_id, "SKIPPED")
                mprint(f"<Node:{node_id}> Skip task {task_name} due to conditional branch.")
                result = workflow_data
            else:
                start_time = time.time()
                if workflow_data is not None and node_id:
                    update_timeline(workflow_data, node_id, "RUNNING")
                try:
                    try:
                        result = func(*args, **kwargs)
                    except WorkflowStopped:
                        if workflow_data is not None:
                            request_stop(workflow_data.get("rid"))
                        return workflow_data
                    except WorkflowPaused as exc:
                        if workflow_data is not None:
                            request_pause(workflow_data, node_id if not exc.child_rid else None, exc.child_rid)
                            if node_id:
                                update_timeline(workflow_data, node_id, "WAITING")
                                wf = Workflow(workflow_data)
                                wf.set_node_status(node_id, 102)
                                return wf.data
                        return workflow_data
                    except TaskRetry as exc:
                        if workflow_data is not None and stop_requested(workflow_data):
                            return exc.task
                        if workflow_data is not None and pause_requested(workflow_data):
                            if node_id:
                                update_timeline(exc.task, node_id, "WAITING")
                            return exc.task
                        retry_data = exc.task.copy()
                        retry_data.pop("node_id", None)
                        try:
                            scheduled = self.schedule_retry(
                                args=(retry_data, node_id),
                                kwargs={},
                                countdown=exc.retry_delay,
                                max_retries=self.max_retries,
                            )
                        except RetryScheduled:
                            if node_id:
                                update_timeline(retry_data, node_id, "WAITING")
                                if workflow_data is not None:
                                    update_timeline(workflow_data, node_id, "WAITING")
                            raise
                        if node_id:
                            update_timeline(retry_data, node_id, "WAITING")
                            if workflow_data is not None and "node_timeline" in retry_data:
                                workflow_data["node_timeline"] = retry_data["node_timeline"]
                        raise scheduled
                except RetryScheduled:
                    raise
                except Exception as exc:
                    if workflow_data is not None:
                        if node_id:
                            update_timeline(workflow_data, node_id, "FAILED")
                        wf = Workflow(workflow_data)
                        if node_id:
                            wf.set_node_status(node_id, 500)
                            elapsed_time = time.time() - start_time
                            workflow_data.setdefault("node_run_time", {})[node_id] = elapsed_time
                            node = wf.get_node(node_id)
                            if node:
                                node.run_time = elapsed_time
                        if isinstance(exc, WorkflowExecutionError):
                            for failure in exc.failures:
                                add_failure(workflow_data, failure)
                        if not any(failure.get("node_id") == node_id for failure in workflow_data.get("failures", [])):
                            add_failure(workflow_data, node_failure(exc, workflow_data, node_id, task_name))
                        if not workflow_data.get("_batch_collecting"):
                            wf.report_workflow_status(500, task_name)
                    raise

            try:
                # Try best-effort to report node finished for UI progress
                if node_id:
                    result_data = result if isinstance(result, dict) else (workflow_data or {})
                    update_timeline(result_data, node_id, "SKIPPED" if node_id in result_data.get("skipped_nodes", []) else "SUCCEEDED")
                    wf = Workflow(result_data)
                    if node_id not in result_data.get("skipped_nodes", []):
                        wf.set_node_status(node_id, 200)
                    if not (workflow_data or {}).get("_batch_collecting"):
                        wf.report_node_status(node_id)
            except Exception as _e:
                # Do not break task result on progress reporting failures
                mprint.error(f"report_node_status failed after task {task_name}: {type(_e).__name__}")
            return result

        self.runtime_task = workflow_runtime.task(name=task_name, max_retries=max_retries)(_wrapped)

    def schedule_retry(
        self,
        *,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        countdown: float,
        max_retries: int,
    ) -> RetryScheduled:
        retries = current_retries()
        if retries >= max_retries:
            raise MaxRetriesExceededError(f"Task {self.name} exceeded max retries ({max_retries})")
        return RetryScheduled(
            task_name=self.name,
            retry_args=args,
            retry_kwargs=kwargs,
            countdown=countdown,
            retries=retries + 1,
            max_retries=max_retries,
        )

    def __call__(self, *args, **kwargs):
        return self.runtime_task(*args, **kwargs)

    def s(self, *args, **kwargs) -> TaskSignature:
        return TaskSignature(self, args=args, kwargs=kwargs, immutable=False)

    def si(self, *args, **kwargs) -> TaskSignature:
        return TaskSignature(self, args=args, kwargs=kwargs, immutable=True)

    def delay(self, *args, **kwargs) -> TaskHandle:
        return self.runtime_task.delay(*args, **kwargs)

    def apply_async(self, *args, **kwargs) -> TaskHandle:
        return self.runtime_task.apply_async(*args, **kwargs)

    def retry(self, workflow_data: dict, node_id: str, retry_delay: int | None = None):
        delay = self.retry_delay if retry_delay is None else retry_delay
        task_data = workflow_data.copy()
        task_data["node_id"] = node_id
        raise TaskRetry(self.func_name, task_data, delay)


@overload
def task(func: Callable[..., Any]) -> Task: ...


@overload
def task(*, max_retries: int = 300, retry_delay: int = 1) -> Callable[[Callable[..., Any]], Task]: ...


def task(func: Optional[F] = None, *, max_retries: int = 300, retry_delay: int = 1) -> Union[Task, Callable[[F], Task]]:
    """Decorator that creates a Task instance registered on the in-process workflow runtime."""
    if func is None:
        return lambda f: Task(f, max_retries=max_retries, retry_delay=retry_delay)
    return Task(func, max_retries=max_retries, retry_delay=retry_delay)


def _to_signature(item: Any) -> TaskSignature:
    if isinstance(item, TaskSignature):
        return item
    if isinstance(item, tuple) and len(item) == 3:
        task_obj, args, kwargs = item
        if hasattr(task_obj, "s"):
            return task_obj.s(*args, **kwargs)
        return TaskSignature(task_obj, args=tuple(args), kwargs=dict(kwargs))
    if hasattr(item, "s"):
        return item.s()
    if callable(item):
        return TaskSignature(item)
    raise TypeError(f"Unsupported workflow chain step: {type(item).__name__}")


class Chain:
    """Sequential chain of workflow task steps executed on the in-process runtime."""

    def __init__(self, *tasks):
        self.steps: tuple[TaskSignature, ...] = tuple(_to_signature(item) for item in tasks)

    def __call__(self, initial_data) -> TaskHandle:
        return workflow_runtime.execute_chain(self.steps, initial_data)


def chain(*tasks) -> Chain:
    """Create a chain of tasks that will be executed sequentially."""
    return Chain(*tasks)


def timer(func):
    """Timer decorator for performance monitoring."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        elapsed_time = end_time - start_time

        # Preserve input node_run_time if it exists
        input_run_times = {}
        if len(args) > 0 and isinstance(args[0], dict) and "node_run_time" in args[0]:
            input_run_times = args[0]["node_run_time"].copy()
        if len(args) > 1:
            node_id = args[1]
        else:
            node_id = kwargs.get("node_id")
        mprint(f"<Node:{node_id}> Function {func.__name__} took {elapsed_time} seconds to run.")
        if node_id is not None and isinstance(result, dict):
            # Store in node_run_time dict - merge with input run times
            if "node_run_time" not in result:
                result["node_run_time"] = {}
            # Merge with input run times first
            result["node_run_time"].update(input_run_times)
            # Then add current node's run time
            result["node_run_time"][node_id] = elapsed_time

            # Also update the node's run_time field directly
            from utilities.workflow import Workflow
            try:
                workflow = Workflow(result)
                node = workflow.get_node(node_id=node_id)
                if node:
                    node.run_time = elapsed_time
                    result = workflow.data
            except Exception as exc:
                # If we can't update the node, at least we have it in node_run_time
                mprint.warning(f"Failed to store run_time on node {node_id}: {type(exc).__name__}")
        return result

    return wrapper


@workflow_runtime.task(name="tasks.on_finish")
def on_finish(workflow_data: dict):
    workflow = Workflow(workflow_data)

    # Ensure all nodes have their run_time set from node_run_time dict if available
    if isinstance(workflow_data, dict) and "node_run_time" in workflow_data:
        for node_id, run_time in workflow_data["node_run_time"].items():
            node = workflow.get_node(node_id=node_id)
            if node and (not hasattr(node, 'run_time') or node.run_time < 0):
                node.run_time = run_time

    workflow.clean_workflow_data()
    if not workflow.report_workflow_status(200):
        raise RuntimeError(f"Failed to persist workflow completion status for rid={workflow.record_id}")
    return workflow.data


def on_error(*args, **kwargs):
    mprint.error("Workflow execution failed")
    workflow_data = args[-1]
    workflow = Workflow(workflow_data)
    workflow.report_workflow_status(500)
    return True


# Export all components
__all__ = [
    "task",
    "Task",
    "TaskError",
    "TaskRetry",
    "Chain",
    "chain",
    "timer",
    "on_finish",
    "on_error",
]

_TASK_MODULES = (
    "llms",
    "tools",
    "output",
    "triggers",
    "vector_db",
    "web_crawlers",
    "media_editing",
    "relational_db",
    "control_flows",
    "file_processing",
    "text_processing",
    "image_generation",
    "media_processing",
)


def register_builtin_task_modules() -> None:
    for module_name in _TASK_MODULES:
        import_module(f"{__name__}.{module_name}")


register_builtin_task_modules()
