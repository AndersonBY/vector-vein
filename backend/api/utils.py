# -*- coding: utf-8 -*-
# @Author: Bi Ying
# @Date:   2023-05-15 14:21:40
# @Last Modified by:   Bi Ying
# @Last Modified time: 2024-07-01 18:34:20
from copy import deepcopy
from datetime import datetime
import hashlib
from typing import Any, Type, TypeVar

from models import (
    Workflow,
    WorkflowRunRecord,
)
from models.base import BaseModel
from utilities.general import mprint_with_name
from utilities.config import cache


mprint = mprint_with_name(name="Workflow Runner")


T = TypeVar("T", bound=BaseModel)


def get_user_object_general(ObjectClass: Type[T], **kwargs) -> tuple[int, str, T | None]:
    if len(kwargs) == 0:
        return 500, "wrong args", None
    try:
        object = ObjectClass.get(*[getattr(ObjectClass, key) == value for key, value in kwargs.items()])
    except ObjectClass.DoesNotExist:
        return 404, "not exist", None
    return 200, "", object


def run_workflow_common(
    workflow_data: dict[str, Any],
    workflow: Workflow,
    run_from=WorkflowRunRecord.RunFromTypes.WEB,
    workflow_version: str | int | None = None,
    parent_rid: str | None = None,
    record_id: str | None = None,
    submission_key: str | None = None,
) -> str:
    from background_task.workflow_tasks import run_workflow
    from utilities.workflow_timeline import reset_run, initialize_timeline
    
    if (record_id is None) != (submission_key is None):
        raise ValueError("record_id and submission_key must be supplied together")
    if record_id is not None:
        from uuid import UUID
        record_id = UUID(record_id).hex
        if not isinstance(submission_key, str) or not 1 <= len(submission_key) <= 128:
            raise ValueError("Invalid workflow submission identity")
    workflow_data["wid"] = workflow.wid.hex
    reset_run(workflow_data)

    from utilities.workflow_stopping import get_active_count, register_child, request_stop, stop_requested
    from utilities.workflow_recovery import claim_execution, process_owner
    from task_agent.workflow_bridge import WorkflowBridgeError, is_workflow_bridge_client, is_workflow_bridge_invalid
    from workflow_runtime import DispatchRejectedError, workflow_runtime

    if is_workflow_bridge_invalid():
        raise DispatchRejectedError("Desktop workflow bridge configuration is invalid")
    bridged_client = not workflow_runtime.eager and is_workflow_bridge_client()
    # Forwarding child processes are submitters, not execution owners; the desktop owner claims on admission.
    if not bridged_client:
        claim_execution(workflow_data)
    else:
        workflow_data["_bridge_pending"] = True
        workflow_data["_submitter_owners"] = [process_owner()]
    with cache.transact(), WorkflowRunRecord._meta.database.atomic():
        current_workflow = Workflow.get_or_none((Workflow.wid == workflow.wid) & (Workflow.status != "DELETED"))
        if current_workflow is None:
            raise ValueError("Workflow not found or deleted")
        parent_submission: str | None = None
        if parent_rid and submission_key is None:
            parent_record = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == parent_rid)
            raw_parent_sub = (
                parent_record.data.get("_task_agent_submission")
                if parent_record is not None and isinstance(parent_record.data, dict)
                else None
            )
            if isinstance(raw_parent_sub, str) and raw_parent_sub:
                parent_submission = raw_parent_sub
        if bridged_client and submission_key is None and parent_submission is None:
            raise DispatchRejectedError("Workflow submission identity is required for desktop bridge dispatch")
        if record_id is not None:
            existing = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == record_id)
            if existing is not None:
                if existing.workflow_id != workflow.wid or existing.data.get("_task_agent_submission") != submission_key:
                    raise ValueError("Workflow submission identity conflict")
                # A committed record may already have been published, even if its response was lost.
                return existing.rid.hex
            workflow_data["_task_agent_submission"] = submission_key
        record: WorkflowRunRecord = WorkflowRunRecord.create(
            **({"rid": UUID(record_id)} if record_id else {}),
            workflow=current_workflow,
            data=workflow_data,
            status="RUNNING",
            run_from=run_from,
            schedule_time=datetime.now() if run_from == WorkflowRunRecord.RunFromTypes.SCHEDULE else None,
            workflow_version=workflow_version or current_workflow.version,
        )
        workflow_data["rid"] = record.rid.hex
        if parent_submission is not None and "_task_agent_submission" not in workflow_data:
            workflow_data["_task_agent_submission"] = hashlib.sha256(
                f"{parent_submission}:child:{record.rid.hex}".encode("utf-8")
            ).hexdigest()
        record.data = workflow_data
        record.save()
        if parent_rid:
            register_child(parent_rid, record.rid.hex)
            if stop_requested({"rid": parent_rid}):
                request_stop(record.rid.hex)
                return record.rid.hex
    initialize_timeline(workflow_data)

    # Pre-mark status so UI can reflect queued state immediately
    try:
        cache.set(f"workflow:record:{record.rid.hex}", 202, 60 * 60)
        cache.set(f"workflow:record:finished_nodes:{record.rid.hex}", [], 60 * 60)
    except Exception as exc:
        mprint.warning(f"Failed to pre-mark workflow cache for rid={record.rid.hex}: {type(exc).__name__}")

    # Dispatch workflow on the in-process workflow runtime using an isolated snapshot
    try:
        dispatch_payload = workflow_data if workflow_runtime.eager else deepcopy(workflow_data)
        async_res = run_workflow.delay(dispatch_payload)
        mprint(f"Queued workflow.run rid={record.rid.hex} task_id={getattr(async_res, 'id', 'unknown')}")
    except Exception as exc:
        mprint.error(f"Failed to enqueue workflow task: {exc}")
        definitive_reject = isinstance(exc, DispatchRejectedError) or (
            isinstance(exc, WorkflowBridgeError) and not exc.uncertain
        )
        if definitive_reject:
            # Settle definitively rejected pre-execution runs as FAILED; preserve uncertain errors as RUNNING/UNKNOWN.
            try:
                from utilities.workflow import Workflow as WorkflowRunner
                from utilities.workflow_errors import add_failure, node_failure

                with cache.transact():
                    latest = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == record.rid)
                    if (
                        latest is not None
                        and latest.status in ("RUNNING", "QUEUED")
                        and not get_active_count(latest, record.rid.hex)
                    ):
                        latest_data = deepcopy(latest.data) if isinstance(latest.data, dict) else {}
                        latest_data["rid"] = latest.rid.hex
                        if not any(
                            entry.get("started_at") is not None
                            for entry in latest_data.get("node_timeline", {}).values()
                            if isinstance(entry, dict)
                        ):
                            add_failure(latest_data, node_failure(exc, latest_data, "", "workflow.run"))
                            WorkflowRunner(latest_data).report_workflow_status(500, "workflow.run")
            except Exception as settle_exc:
                mprint.warning(f"Failed to settle definitively rejected run rid={record.rid.hex}: {type(settle_exc).__name__}")
        raise

    return record.rid.hex


class JResponse(dict):
    def __init__(self, status=200, data=None, msg="", **kwargs):
        if data is None:
            data = {}
        response_data = {"status": status, "msg": msg, "data": data}
        super().__init__(response_data, **kwargs)
