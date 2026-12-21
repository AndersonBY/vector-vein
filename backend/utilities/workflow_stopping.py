"""Cooperative run admission and draining, shared by the API and task workers."""
from copy import deepcopy
from datetime import datetime
from functools import wraps
import logging
from uuid import UUID

from models import WorkflowRunRecord
from utilities.config import cache
from utilities.workflow_timeline import merge_timeline, update_timeline
from workflow_runtime import clear_current_continuation


logger = logging.getLogger(__name__)

TERMINAL = ("FINISHED", "FAILED", "STOPPED")
COORDINATION_FIELDS = ("_active_count", "_child_runs", "_parent_run", "_admitted_generations", "_task_agent_submission")


class WorkflowStopped(Exception):
    """A nested run stopped without producing a successful result."""


def _key(rid, suffix):
    return f"workflow:record:{rid}:stop:{suffix}"


def _normalized_rid(rid) -> str | None:
    if not rid:
        return None
    try:
        return UUID(str(rid)).hex
    except (ValueError, TypeError, AttributeError):
        return None


def _record(rid):
    normalized = _normalized_rid(rid)
    if normalized is None:
        return None
    return WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == normalized)


def get_active_count(record, rid) -> int:
    if record is not None and isinstance(record.data, dict) and "_active_count" in record.data:
        raw = record.data.get("_active_count", 0)
        return raw if isinstance(raw, int) and raw > 0 else 0
    cached = cache.get(_key(rid, "active"), 0)
    return cached if isinstance(cached, int) and cached > 0 else 0


def get_children(record, rid) -> list[str]:
    children: list[str] = []
    if record is not None and isinstance(record.data, dict):
        stored = record.data.get("_child_runs", [])
        if isinstance(stored, list):
            for item in stored:
                if isinstance(item, str) and item not in children:
                    children.append(item)
    cached = cache.get(_key(rid, "children"), [])
    if isinstance(cached, list):
        for item in cached:
            if isinstance(item, str) and item not in children:
                children.append(item)
    return children


def get_parent(record, rid) -> str | None:
    if record is not None and isinstance(record.data, dict):
        stored = record.data.get("_parent_run")
        if isinstance(stored, str) and stored:
            return stored
    cached = cache.get(_key(rid, "parent"))
    return cached if isinstance(cached, str) and cached else None


def _finish_stopping(rid):
    record = _record(rid)
    if record is None or record.status != "STOPPING" or get_active_count(record, rid):
        return
    children = [_record(child_id) for child_id in get_children(record, rid)]
    if any(child and child.status not in TERMINAL for child in children):
        return
    data = deepcopy(record.data)
    merge_timeline(data)
    failed = next((child for child in children if child and child.status == "FAILED"), None)
    if failed:
        from utilities.workflow import Workflow
        from utilities.workflow_errors import add_failure
        for failure in failed.data.get("failures", []):
            add_failure(data, failure)
        Workflow(data).report_workflow_status(500, "workflow.child")
        from utilities.workflow_feedback import wake_parent
        wake_parent(rid)
        parent = get_parent(record, rid)
        if parent:
            _finish_stopping(parent)
        return
    for node_id, entry in list(data.get("node_timeline", {}).items()):
        if entry.get("status") in ("PENDING", "WAITING", "RUNNING"):
            update_timeline(data, node_id, "STOPPED")
    changed = WorkflowRunRecord.update(status="STOPPED", data=data, end_time=datetime.now()).where(
        WorkflowRunRecord.rid == rid, WorkflowRunRecord.status == "STOPPING").execute()
    if changed:
        cache.set(f"workflow:record:{rid}", 200, 60 * 60)
        record.status, record.data = "STOPPED", data
        from utilities.workflow_feedback import wake_parent
        wake_parent(rid)
        parent = get_parent(record, rid)
        if parent:
            _finish_stopping(parent)


def request_stop(rid):
    with cache.transact():
        record = _record(rid)
        if record is None:
            return None
        if record.status not in TERMINAL:
            WorkflowRunRecord.update(status="STOPPING").where(
                WorkflowRunRecord.rid == rid, ~WorkflowRunRecord.status.in_(TERMINAL)).execute()
            for child in get_children(record, rid):
                request_stop(child)
            _finish_stopping(rid)
        result = _record(rid)
    from utilities.workflow_feedback import wake_parent
    wake_parent(rid)
    return result


def register_child(parent_rid, child_rid):
    """Called under the admission transaction before a child can be dispatched."""
    parent_record = _record(parent_rid)
    children = get_children(parent_record, parent_rid)
    if child_rid not in children:
        children = [*children, child_rid]
    if parent_record is not None and isinstance(parent_record.data, dict):
        parent_data = deepcopy(parent_record.data)
        parent_data["_child_runs"] = children
        WorkflowRunRecord.update(data=parent_data).where(WorkflowRunRecord.rid == parent_record.rid).execute()
    child_record = _record(child_rid)
    if child_record is not None and isinstance(child_record.data, dict):
        child_data = deepcopy(child_record.data)
        child_data["_parent_run"] = parent_rid
        WorkflowRunRecord.update(data=child_data).where(WorkflowRunRecord.rid == child_record.rid).execute()
    cache.set(_key(parent_rid, "children"), children)
    cache.set(_key(child_rid, "parent"), parent_rid)


def stop_requested(data):
    record = _record(data.get("rid"))
    return record is not None and record.status in ("STOPPING", "STOPPED")


def _clear_continuation():
    clear_current_continuation()


def guarded_execution(func):
    """Admit work atomically with stop; retain completed results before draining."""
    @wraps(func)
    def wrapped(*args, **kwargs):
        from utilities.workflow_feedback import CHECKPOINT_FIELDS, finish_pausing, pause_requested, wake_parent
        data = kwargs.get("workflow_data")
        if data is None:
            data = next((arg for arg in args if isinstance(arg, dict)), None)
        rid = data.get("rid") if isinstance(data, dict) else None
        node_id = kwargs.get("node_id")
        if node_id is None and len(args) > 1 and isinstance(args[1], str):
            node_id = args[1]
        admitted = False
        normalized_rid = _normalized_rid(rid)
        result = None
        func_exc: BaseException | None = None
        try:
            with cache.transact():
                record = _record(normalized_rid)
                if normalized_rid is not None and record is None:
                    # A deleted or missing persistent run must never execute queued work.
                    _clear_continuation()
                    return data
                stale = (
                    record is not None
                    and isinstance(data, dict)
                    and data.get("feedback_generation", 0) != record.data.get("feedback_generation", 0)
                )
                waiting = (
                    record is not None
                    and isinstance(data, dict)
                    and (record.status == "PAUSED" or record.data.get("_feedback_waiting") and not data.get("_batch_collecting"))
                )
                completed = (
                    record is not None
                    and node_id
                    and record.data.get("node_timeline", {}).get(node_id, {}).get("status") in ("SUCCEEDED", "SKIPPED")
                )
                if record is not None and (record.status in (*TERMINAL, "STOPPING") or stale or waiting):
                    _clear_continuation()
                    return deepcopy(record.data) if stale else data
                if completed:
                    # Already-completed or conditionally skipped nodes must not abort downstream steps or on_finish.
                    completed_data = deepcopy(record.data)
                    if isinstance(data, dict):
                        for skipped in data.get("skipped_nodes", []):
                            if skipped not in completed_data.setdefault("skipped_nodes", []):
                                completed_data["skipped_nodes"].append(skipped)
                        for pair in data.get("skipped_branch_handles", []):
                            if pair not in completed_data.setdefault("skipped_branch_handles", []):
                                completed_data["skipped_branch_handles"].append(deepcopy(pair))
                    return completed_data
                if record is not None and isinstance(data, dict):
                    from utilities.workflow_recovery import claim_execution, OWNERS
                    data[OWNERS] = record.data.get(OWNERS, [])
                    claim_execution(data)
                    new_active = get_active_count(record, normalized_rid) + 1
                    saved = {**record.data, OWNERS: data[OWNERS], "_active_count": new_active}
                    WorkflowRunRecord.update(data=saved).where(WorkflowRunRecord.rid == normalized_rid).execute()
                    admitted = True
                    try:
                        cache.set(_key(normalized_rid, "active"), new_active)
                    except Exception as cache_exc:
                        logger.warning(
                            "Failed to update cached active lease on admission for rid=%s (%s)",
                            normalized_rid,
                            type(cache_exc).__name__,
                        )
            result = func(*args, **kwargs)
            return result
        except BaseException as exc:
            func_exc = exc
            raise
        finally:
            if admitted and normalized_rid is not None:
                persist_error: Exception | None = None
                lease_released = False
                try:
                    with cache.transact():
                        try:
                            current = _record(normalized_rid)
                            snapshot = result if isinstance(result, dict) else data
                            if current and current.status not in TERMINAL and isinstance(snapshot, dict):
                                saved = deepcopy(current.data)
                                if node_id:
                                    completed_node = next((node for node in snapshot.get("nodes", []) if node["id"] == node_id), None)
                                    if completed_node:
                                        saved["nodes"] = [deepcopy(completed_node) if node["id"] == node_id else node for node in saved.get("nodes", [])]
                                    for field in ("node_run_time", "async_tasks"):
                                        saved.setdefault(field, {}).update(snapshot.get(field, {}))
                                    for skipped in snapshot.get("skipped_nodes", []):
                                        if skipped not in saved.setdefault("skipped_nodes", []):
                                            saved["skipped_nodes"].append(skipped)
                                    for pair in snapshot.get("skipped_branch_handles", []):
                                        if pair not in saved.setdefault("skipped_branch_handles", []):
                                            saved["skipped_branch_handles"].append(deepcopy(pair))
                                elif isinstance(result, dict):
                                    saved = deepcopy(snapshot)
                                for field in (*CHECKPOINT_FIELDS, *COORDINATION_FIELDS):
                                    if field in current.data:
                                        saved[field] = deepcopy(current.data[field])
                                saved["rid"] = normalized_rid
                                if snapshot.get("wid"):
                                    saved["wid"] = snapshot["wid"]
                                saved.pop("_batch_collecting", None)
                                saved[OWNERS] = list(current.data.get(OWNERS, []))
                                merge_timeline(saved)
                                # Preserve the in-memory completed node timeline even if diskcache writes failed.
                                if isinstance(snapshot.get("node_timeline"), dict):
                                    saved_tl = saved.setdefault("node_timeline", {})
                                    for tl_id, tl_entry in snapshot["node_timeline"].items():
                                        if not isinstance(tl_entry, dict):
                                            continue
                                        prev = saved_tl.get(tl_id)
                                        if prev is None or (
                                            tl_entry.get("status") in ("SUCCEEDED", "FAILED", "SKIPPED", "STOPPED")
                                            and prev.get("status") not in ("SUCCEEDED", "FAILED", "SKIPPED", "STOPPED")
                                        ):
                                            saved_tl[tl_id] = deepcopy(tl_entry)
                                WorkflowRunRecord.update(data=saved).where(
                                    WorkflowRunRecord.rid == normalized_rid, ~WorkflowRunRecord.status.in_(TERMINAL)).execute()
                        except Exception as exc:
                            persist_error = exc
                            logger.error("Failed to persist workflow checkpoint for rid=%s (%s)", normalized_rid, type(exc).__name__)
                        finally:
                            # Always release execution lease independently of checkpoint persistence.
                            latest = _record(normalized_rid)
                            new_active = max(0, get_active_count(latest, normalized_rid) - 1)
                            if latest is not None and isinstance(latest.data, dict):
                                try:
                                    latest_data = deepcopy(latest.data)
                                    latest_data["_active_count"] = new_active
                                    WorkflowRunRecord.update(data=latest_data).where(
                                        WorkflowRunRecord.rid == latest.rid).execute()
                                    lease_released = True
                                except Exception as lease_exc:
                                    logger.error(
                                        "Failed to update durable active lease for rid=%s (%s)",
                                        normalized_rid,
                                        type(lease_exc).__name__,
                                    )
                            try:
                                cache.set(_key(normalized_rid, "active"), new_active)
                            except Exception as cache_exc:
                                logger.warning(
                                    "Failed to update cached active lease for rid=%s (%s)",
                                    normalized_rid,
                                    type(cache_exc).__name__,
                                )
                            _finish_stopping(normalized_rid)
                            finish_pausing(normalized_rid)
                            if stop_requested({"rid": normalized_rid}) or pause_requested({"rid": normalized_rid}):
                                _clear_continuation()
                            parent = get_parent(latest, normalized_rid)
                            if parent:
                                _finish_stopping(parent)
                except Exception as tx_exc:
                    logger.error("Cleanup transaction failed for rid=%s (%s)", normalized_rid, type(tx_exc).__name__)
                    if not lease_released:
                        try:
                            with WorkflowRunRecord._meta.database.atomic():
                                latest = _record(normalized_rid)
                                if latest is not None and isinstance(latest.data, dict):
                                    raw_active = latest.data.get("_active_count", 0)
                                    current_active = raw_active if isinstance(raw_active, int) and raw_active > 0 else 0
                                    latest_data = deepcopy(latest.data)
                                    latest_data["_active_count"] = max(0, current_active - 1)
                                    WorkflowRunRecord.update(data=latest_data).where(
                                        WorkflowRunRecord.rid == latest.rid).execute()
                        except Exception as fallback_exc:
                            logger.error(
                                "Fallback durable lease release failed for rid=%s (%s)",
                                normalized_rid,
                                type(fallback_exc).__name__,
                            )
                wake_parent(normalized_rid)
                current = _record(normalized_rid)
                if current and current.status == "PAUSED":
                    for child in current.data.get("pending_feedback_runs", []):
                        wake_parent(child)
                if persist_error is not None and func_exc is None:
                    raise persist_error
    return wrapped
