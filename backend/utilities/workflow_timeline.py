"""Small per-run node progress snapshots; cache failures never affect execution."""
import logging
import sqlite3
import time
from copy import deepcopy

from utilities.config import cache


TTL = 24 * 60 * 60
logger = logging.getLogger(__name__)
_CACHE_ERRORS = (OSError, sqlite3.Error, RuntimeError, AttributeError, LookupError, TypeError, ValueError)
_TERMINAL_NODE_STATUSES = frozenset({"SUCCEEDED", "FAILED", "SKIPPED", "STOPPED"})
_STATUS_RANK = {
    "PENDING": 0,
    "RUNNING": 1,
    "WAITING": 1,
    "SUCCEEDED": 2,
    "FAILED": 2,
    "SKIPPED": 2,
    "STOPPED": 2,
}


def _merge_entry(existing, incoming):
    if not isinstance(existing, dict):
        return deepcopy(incoming) if isinstance(incoming, dict) else existing
    if not isinstance(incoming, dict):
        return existing
    existing_status = existing.get("status")
    incoming_status = incoming.get("status")
    # Monotonic rule: a stale cached nonterminal entry must never overwrite a durable terminal entry.
    if existing_status in _TERMINAL_NODE_STATUSES and incoming_status not in _TERMINAL_NODE_STATUSES:
        return existing
    if incoming_status in _TERMINAL_NODE_STATUSES and existing_status not in _TERMINAL_NODE_STATUSES:
        return deepcopy(incoming)
    if existing_status in _TERMINAL_NODE_STATUSES and incoming_status in _TERMINAL_NODE_STATUSES:
        existing_done = existing.get("finished_at") or 0
        incoming_done = incoming.get("finished_at") or 0
        return deepcopy(incoming) if incoming_done > existing_done else existing
    if _STATUS_RANK.get(incoming_status, -1) < _STATUS_RANK.get(existing_status, -1):
        return existing
    return deepcopy(incoming)


def _key(data):
    rid = data.get("rid")
    return f"workflow:record:node_timeline:{rid}" if isinstance(rid, str) and rid else None


def _entry(node):
    metadata = node.get("data", {})
    entry = {
        "node_id": node["id"], "node_type": node.get("type", ""),
        "task_name": metadata.get("task_name", ""), "status": "PENDING",
        "started_at": None, "finished_at": None, "run_time": None,
    }
    if isinstance(metadata.get("title"), str):
        entry["title"] = metadata["title"][:200]
    return entry


def reset_run(data):
    data.pop("_execution_owners", None)
    for key in (
        "failures", "error_task", "error_type", "skipped_nodes", "skipped_branch_handles", "node_run_time", "node_timeline",
        "original_workflow_data", "async_tasks", "__node_id_map", "_batch_collecting",
        "pending_feedback_nodes", "pending_feedback_runs", "feedback_answers", "feedback_generation",
        "_feedback_waiting", "feedback_resume_ready", "feedback_submissions",
        "_active_count", "_child_runs", "_parent_run", "_admitted_generations",
        "_task_agent_submission", "_bridge_pending", "_submitter_owners",
    ):
        data.pop(key, None)
    for node in data.get("nodes", []):
        node.setdefault("data", {})["artifacts"] = []
        for key in ("status", "run_time", "started_at", "finished_at"):
            node.pop(key, None)
            node.get("data", {}).pop(key, None)
    for related in data.get("related_workflows", {}).values():
        if isinstance(related, dict):
            reset_run(related)
    # Use the same DAG as execution, including isolated runnable nodes.
    from utilities.workflow import Workflow
    workflow = Workflow(deepcopy(data))
    runnable = workflow.dag.get_all_nodes()
    data["node_timeline"] = {
        node["id"]: _entry(node) for node in data.get("nodes", [])
        if node["id"] in runnable and not node.get("ignored")
        and node.get("category") not in ("triggers", "assistedNodes")
    }


def read_timeline(data):
    local = data.get("node_timeline")
    result = deepcopy(local) if isinstance(local, dict) else {}
    key = _key(data)
    try:
        if key:
            cached = cache.get(key, {})
            if isinstance(cached, dict):
                for node_id, entry in cached.items():
                    result[node_id] = _merge_entry(result.get(node_id), entry)
    except _CACHE_ERRORS as exc:
        logger.warning("Failed to read workflow timeline cache for key=%s (%s)", key, type(exc).__name__)
    return result


def initialize_timeline(data):
    key = _key(data)
    try:
        if key:
            cache.set(key, data.get("node_timeline", {}), TTL)
    except _CACHE_ERRORS as exc:
        logger.warning("Failed to initialize workflow timeline cache for key=%s (%s)", key, type(exc).__name__)


def update_timeline(data, node_id, status):
    try:
        _update_timeline(data, node_id, status)
    except _CACHE_ERRORS as exc:
        # Progress must never replace a task result or its original exception.
        logger.warning(
            "Failed to update workflow timeline for node_id=%s status=%s (%s)",
            node_id,
            status,
            type(exc).__name__,
        )


def _update_timeline(data, node_id, status):
    node = next((node for node in data.get("nodes", []) if node.get("id") == node_id), None)
    if node is None:
        return
    now = int(time.time() * 1000)

    def update(current):
        previous = current.get(node_id)
        if not isinstance(previous, dict):
            local_timeline = data.get("node_timeline")
            previous = local_timeline.get(node_id) if isinstance(local_timeline, dict) else None
        entry = _entry(node)
        if isinstance(previous, dict):
            for key in ("status", "started_at", "finished_at", "run_time"):
                if key in previous:
                    entry[key] = previous[key]
        entry["status"] = status
        if status in ("RUNNING", "WAITING") and entry["started_at"] is None:
            entry["started_at"] = now
        if status in ("SUCCEEDED", "FAILED", "SKIPPED", "STOPPED"):
            entry["finished_at"] = now
            entry["run_time"] = max(0, (now - entry["started_at"]) / 1000) if entry["started_at"] is not None else None
        else:
            entry["finished_at"] = entry["run_time"] = None
        current[node_id] = entry
        return current

    # Only publish the changed node, never a stale sibling snapshot.
    local = data.get("node_timeline")
    local = update(deepcopy(local) if isinstance(local, dict) else {})
    data["node_timeline"] = local
    key = _key(data)
    if not key:
        return
    try:
        with cache.transact():
            cached = cache.get(key, {})
            merged = deepcopy(cached) if isinstance(cached, dict) else {}
            for tid, entry in local.items():
                merged[tid] = _merge_entry(merged.get(tid), entry)
            merged = update(merged)
            cache.set(key, merged, TTL)
        for tid, entry in merged.items():
            local[tid] = _merge_entry(local.get(tid), entry)
        data["node_timeline"] = local
    except _CACHE_ERRORS as exc:
        logger.warning(
            "Failed to persist workflow timeline transaction for key=%s node_id=%s (%s)",
            key,
            node_id,
            type(exc).__name__,
        )


def merge_timeline(data):
    data["node_timeline"] = read_timeline(data)
