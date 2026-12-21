"""Durable HumanFeedback checkpoints for the local workflow runner."""
from copy import deepcopy
import hashlib
import json
import logging

from models import WorkflowRunRecord
from utilities.config import cache
from utilities.workflow_timeline import merge_timeline


logger = logging.getLogger(__name__)


CHECKPOINT_FIELDS = ("pending_feedback_nodes", "pending_feedback_runs", "feedback_answers", "feedback_generation", "_feedback_waiting", "feedback_resume_ready", "feedback_submissions")


class WorkflowPaused(Exception):
    def __init__(self, child_rid=None):
        self.child_rid = child_rid


def pause_requested(data):
    from utilities.workflow_stopping import _record
    record = _record(data.get("rid"))
    return record is not None and (record.status == "PAUSED" or record.data.get("_feedback_waiting", False))


def request_pause(data, node_id=None, child_rid=None):
    from utilities.workflow_stopping import _record, TERMINAL
    with cache.transact():
        record = _record(data.get("rid"))
        if record is None or record.status in (*TERMINAL, "STOPPING"):
            return
        saved = deepcopy(record.data)
        field, identity = ("pending_feedback_runs", child_rid) if child_rid else ("pending_feedback_nodes", node_id)
        if identity and identity not in saved.setdefault(field, []):
            saved[field].append(identity)
        saved["_feedback_waiting"] = True
        WorkflowRunRecord.update(data=saved).where(WorkflowRunRecord.rid == record.rid).execute()
        for key in CHECKPOINT_FIELDS:
            if key in saved:
                data[key] = deepcopy(saved[key])


def finish_pausing(rid):
    """Called under the admission transaction, after checkpoint snapshots are saved."""
    from utilities.workflow_stopping import _record, get_active_count, get_parent
    record = _record(rid)
    if record is None or record.status not in ("RUNNING", "QUEUED") or not record.data.get("_feedback_waiting"):
        return
    if get_active_count(record, rid):
        return
    data = deepcopy(record.data)
    merge_timeline(data)
    changed = WorkflowRunRecord.update(status="PAUSED", data=data).where(
        WorkflowRunRecord.rid == rid, WorkflowRunRecord.status == record.status).execute()
    if changed:
        cache.set(f"workflow:record:{rid}", 102, 60 * 60)
        record.status, record.data = "PAUSED", data
        parent = get_parent(record, rid)
        if parent:
            request_pause({"rid": parent}, child_rid=rid)
            finish_pausing(parent)


def _activate(record, answers, submission=None):
    data = deepcopy(record.data)
    from task_agent.workflow_bridge import is_workflow_bridge_client, is_workflow_bridge_invalid
    from utilities.workflow_recovery import claim_execution, process_owner
    from workflow_runtime import DispatchRejectedError, workflow_runtime

    if is_workflow_bridge_invalid():
        raise DispatchRejectedError("Desktop workflow bridge configuration is invalid")
    if not workflow_runtime.eager and is_workflow_bridge_client():
        data["_bridge_pending"] = True
        submitters = list(data.get("_submitter_owners", [])) if isinstance(data.get("_submitter_owners"), list) else []
        owner = process_owner()
        if owner not in submitters:
            submitters.append(owner)
        data["_submitter_owners"] = submitters
    else:
        claim_execution(data)
    data["rid"] = record.rid.hex
    data.setdefault("feedback_answers", {}).update(answers)
    next_generation = data.get("feedback_generation", 0) + 1
    if submission is not None:
        key, receipt = submission
        data.setdefault("feedback_submissions", {})[key] = {
            **receipt,
            "status": "activating",
            "activated_generation": next_generation,
        }
    for node in data.get("nodes", []):
        if node["id"] in answers:
            node["data"]["template"].setdefault("human_input", {})["value"] = answers[node["id"]]
    data.update(pending_feedback_nodes=[], pending_feedback_runs=[], _feedback_waiting=False,
                feedback_generation=next_generation, feedback_resume_ready=False)
    WorkflowRunRecord.update(status="RUNNING", data=data, end_time=None).where(
        WorkflowRunRecord.rid == record.rid, WorkflowRunRecord.status == "PAUSED").execute()
    cache.set(f"workflow:record:{record.rid.hex}", 202, 60 * 60)
    return data


def _dispatch(data, *, submission_id=None):
    from background_task.workflow_tasks import run_workflow
    from utilities.workflow_stopping import _record, get_active_count
    try:
        run_workflow.delay(deepcopy(data))
    except Exception:
        with cache.transact():
            record = _record(data["rid"])
            if (
                record
                and record.status == "RUNNING"
                and record.data.get("feedback_generation", 0) == data.get("feedback_generation", 0)
                and not get_active_count(record, data["rid"])
            ):
                # Dispatch may have succeeded: retain every result already checkpointed.
                restored = deepcopy(record.data)
                restored.update(_feedback_waiting=True, feedback_resume_ready=True)
                if submission_id is not None:
                    subs = restored.get("feedback_submissions")
                    if isinstance(subs, dict) and isinstance(subs.get(submission_id), dict):
                        subs[submission_id] = {**subs[submission_id], "status": "dispatch_failed"}
                WorkflowRunRecord.update(status="PAUSED", data=restored).where(
                    WorkflowRunRecord.rid == record.rid, WorkflowRunRecord.status == "RUNNING").execute()
                cache.set(f"workflow:record:{data['rid']}", 102, 60 * 60)
                record.status, record.data = "PAUSED", restored
        raise
    if submission_id is not None:
        with cache.transact():
            record = _record(data["rid"])
            if record is not None and isinstance(record.data, dict):
                subs = record.data.get("feedback_submissions")
                if isinstance(subs, dict) and isinstance(subs.get(submission_id), dict):
                    updated_data = deepcopy(record.data)
                    updated_data["feedback_submissions"][submission_id]["status"] = "dispatched"
                    WorkflowRunRecord.update(data=updated_data).where(WorkflowRunRecord.rid == record.rid).execute()


def _receipt_matches(previous, receipt) -> bool:
    if not isinstance(previous, dict):
        return False
    return (
        previous.get("generation") == receipt["generation"]
        and previous.get("digest") == receipt["digest"]
    )


def resume_run(rid, submissions, *, expected_generation=None, submission_id=None):
    from utilities.workflow_stopping import _record, get_active_count
    data = None
    with cache.transact():
        record = _record(rid)
        if record is None:
            return 404, "record not found", None
        receipt = None
        if submission_id is not None:
            if not isinstance(submission_id, str) or not 1 <= len(submission_id) <= 128 or type(expected_generation) is not int:
                return 400, "invalid feedback identity", record
            receipt = {"generation": expected_generation, "digest": hashlib.sha256(json.dumps(submissions, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
            previous = record.data.get("feedback_submissions", {}).get(submission_id)
            if previous is not None:
                if not _receipt_matches(previous, receipt):
                    return 409, "feedback identity conflict", record
                prev_status = previous.get("status", "dispatched")
                if prev_status == "dispatch_failed":
                    activated_gen = previous.get("activated_generation")
                    current_gen = record.data.get("feedback_generation", 0)
                    children = [_record(child_id) for child_id in record.data.get("pending_feedback_runs", [])]
                    children_done = all(child and child.status == "FINISHED" for child in children)
                    if type(activated_gen) is not int or current_gen != activated_gen:
                        return 409, "workflow checkpoint changed", record
                    if record.status != "PAUSED" or not record.data.get("feedback_resume_ready") or get_active_count(record, rid):
                        return 409, "only a drained paused run can be resumed", record
                    if not children_done:
                        return 409, "resume the pending child runs first", record
                    data = _activate(record, {}, (submission_id, receipt))
                else:
                    return 200, record.status, record
        if data is None:
            if expected_generation is not None and record.data.get("feedback_generation", 0) != expected_generation:
                return 409, "workflow checkpoint changed", record
            if record.status != "PAUSED" or get_active_count(record, rid):
                return 409, "only a drained paused run can be resumed", record
            pending = record.data.get("pending_feedback_nodes", [])
            children = [_record(child_id) for child_id in record.data.get("pending_feedback_runs", [])]
            children_done = all(child and child.status == "FINISHED" for child in children)
            ready = bool(record.data.get("feedback_resume_ready")) and children_done
            if (not pending and not ready) or not children_done:
                return 409, "resume the pending child runs first", record
            if not isinstance(submissions, list) or (not submissions and not ready):
                return 400, "feedback is required", record
            answers = {}
            for entry in submissions:
                if not isinstance(entry, dict):
                    return 400, "invalid feedback entry", record
                node_id, content = entry.get("node_id"), entry.get("content")
                if not isinstance(node_id, str) or node_id not in pending or node_id in answers:
                    return 400, "feedback must identify each pending node exactly once", record
                if not isinstance(content, str) or not content.strip():
                    return 400, "human input must not be blank", record
                answers[node_id] = content
            if set(answers) != set(pending):
                return 400, "feedback is required for every pending node", record
            data = _activate(record, answers, (submission_id, receipt) if receipt is not None else None)
    try:
        _dispatch(data, submission_id=submission_id)
    except Exception:
        return 500, "could not dispatch resumed workflow", _record(rid)
    return 200, "RUNNING", _record(rid)


def wake_parent(rid):
    """Child completion wakes a checkpointed parent without consuming poll retries."""
    from utilities.workflow_stopping import _record, get_active_count, get_parent, request_stop, TERMINAL
    with cache.transact():
        child_record = _record(rid)
        parent_rid = get_parent(child_record, rid)
        parent = _record(parent_rid)
        if parent is None or parent.status != "PAUSED" or get_active_count(parent, parent_rid):
            return
        children = [_record(child_id) for child_id in parent.data.get("pending_feedback_runs", [])]
        if not children or any(child is None for child in children):
            return
        failed = next((child for child in children if child.status == "FAILED"), None)
        if failed:
            request_stop(parent_rid)
            return
        if any(child.status == "STOPPED" for child in children):
            request_stop(parent_rid)
            return
        if any(child.status not in TERMINAL for child in children):
            return
        if parent.data.get("pending_feedback_nodes"):
            data = deepcopy(parent.data)
            data["pending_feedback_runs"] = []
            WorkflowRunRecord.update(data=data).where(WorkflowRunRecord.rid == parent.rid).execute()
            return
        data = _activate(parent, {})
    try:
        _dispatch(data)
    except Exception as exc:
        # The checkpoint remains resumable if dispatch could not be confirmed.
        logger.warning("Failed to dispatch woken parent workflow rid=%s (%s)", parent_rid, type(exc).__name__)
