"""Loopback-only authenticated bridge forwarding Task Agent workflow runs to the desktop owner."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import threading
from typing import Literal
from urllib.parse import urlsplit
import uuid

import httpx


logger = logging.getLogger(__name__)

_ENV = "VECTORVEIN_WORKFLOW_BRIDGE"
_PATH = "/_internal/task-agent/workflow/dispatch"
_ID = re.compile(r"^[0-9a-f]{32}$")
_DEFINITIVE_REJECT_CODES = frozenset(
    {
        "bridge_unavailable",
        "runtime_stopping",
        "dispatch_failed",
        "bridge_forbidden",
        "invalid_request",
        "run_not_found",
        "submission_mismatch",
        "generation_mismatch",
        "invalid_run_state",
    }
)

BridgeMode = Literal["STANDALONE", "OWNER", "CLIENT", "INVALID"]


@dataclass(frozen=True)
class _BridgeState:
    mode: BridgeMode = "STANDALONE"
    endpoint: str | None = None
    token: str | None = None
    owner_pid: int | None = None


_state = _BridgeState()
_state_lock = threading.Lock()
_admission_lock = threading.Lock()


class WorkflowBridgeError(RuntimeError):
    """Sanitized workflow bridge failure distinguishing definitive rejection from uncertainty."""

    def __init__(self, code: str, message: str, *, uncertain: bool = False):
        super().__init__(message)
        self.code = code
        self.uncertain = uncertain


def _loopback_url(base_url: str) -> str:
    parsed = urlsplit(base_url)
    try:
        loopback = bool(parsed.hostname and ipaddress.ip_address(parsed.hostname).is_loopback)
    except ValueError:
        loopback = False
    if (
        parsed.scheme != "http"
        or not loopback
        or not parsed.port
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Workflow bridge requires a numeric HTTP loopback endpoint")
    return base_url.rstrip("/")


def bridge_mode() -> BridgeMode:
    state = _state
    if state.mode == "OWNER" and state.owner_pid != os.getpid():
        return "STANDALONE"
    return state.mode


def start_workflow_bridge(base_url: str) -> None:
    """Activate the owner-side bridge in process memory (never exported to desktop os.environ)."""
    global _state
    endpoint = _loopback_url(base_url)
    token = secrets.token_urlsafe(48)
    with _state_lock:
        _state = _BridgeState(mode="OWNER", endpoint=endpoint, token=token, owner_pid=os.getpid())


def stop_workflow_bridge() -> None:
    global _state
    with _state_lock:
        _state = _BridgeState()


def workflow_bridge_env() -> dict[str, str]:
    """Return child-process environment variables for the desktop-spawned Task Agent server."""
    state = _state
    if state.mode != "OWNER" or state.owner_pid != os.getpid() or not state.endpoint or not state.token:
        return {}
    return {_ENV: json.dumps({"url": state.endpoint, "token": state.token})}


def consume_inherited_workflow_bridge() -> BridgeMode:
    """Pop inherited bridge credentials from os.environ before agent child tools can run.

    Malformed inherited credentials transition the process to ``INVALID`` (fail-closed)
    rather than silently permitting standalone child execution.
    """
    global _state
    raw = os.environ.pop(_ENV, None)
    if raw is None:
        return bridge_mode()
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict) or set(parsed) != {"url", "token"}:
            raise ValueError("Malformed workflow bridge payload")
        url = parsed.get("url")
        token = parsed.get("token")
        if not isinstance(url, str) or not isinstance(token, str) or len(token) < 16:
            raise ValueError("Invalid workflow bridge credentials")
        endpoint = _loopback_url(url)
        with _state_lock:
            _state = _BridgeState(mode="CLIENT", endpoint=endpoint, token=token, owner_pid=None)
        return "CLIENT"
    except (ValueError, TypeError) as exc:
        logger.error("Rejected malformed inherited workflow bridge configuration (%s)", type(exc).__name__)
        with _state_lock:
            _state = _BridgeState(mode="INVALID")
        return "INVALID"


def is_workflow_bridge_client() -> bool:
    state = _state
    return state.mode == "CLIENT" and state.owner_pid is None and bool(state.endpoint) and bool(state.token)


def is_workflow_bridge_invalid() -> bool:
    return _state.mode == "INVALID"


def dispatch_via_workflow_bridge(
    rid: str,
    *,
    generation: int,
    submission_key: str,
) -> tuple[str, str]:
    """Forward an authenticated workflow run submission to the desktop owner's runtime."""
    state = _state
    if state.mode == "INVALID":
        raise WorkflowBridgeError("bridge_invalid", "Desktop workflow bridge configuration is invalid", uncertain=False)
    if state.mode != "CLIENT" or state.owner_pid is not None or not state.endpoint or not state.token:
        raise WorkflowBridgeError("bridge_unconfigured", "Desktop workflow bridge is not configured", uncertain=False)
    if not isinstance(rid, str) or not _ID.fullmatch(rid):
        raise ValueError("Invalid workflow run ID")
    if type(generation) is not int or generation < 0:
        raise ValueError("Invalid workflow generation")
    if not isinstance(submission_key, str) or not 1 <= len(submission_key) <= 128:
        raise ValueError("Invalid workflow submission identity")

    try:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=15.0) as client:
            response = client.post(
                state.endpoint + _PATH,
                headers={"Authorization": f"Bearer {state.token}"},
                json={"rid": rid, "generation": generation, "submission_key": submission_key},
            )
    except httpx.HTTPError as exc:
        raise WorkflowBridgeError(
            "bridge_transport_error",
            f"Desktop workflow dispatch transport failed ({type(exc).__name__})",
            uncertain=True,
        ) from exc

    if response.status_code != 200:
        code = "bridge_rejected"
        try:
            body = response.json()
            if isinstance(body, dict) and isinstance(body.get("error_code"), str):
                code = body["error_code"]
        except ValueError:
            pass
        uncertain = code not in _DEFINITIVE_REJECT_CODES and response.status_code >= 500
        raise WorkflowBridgeError(
            code,
            f"Desktop workflow dispatch failed with HTTP {response.status_code}",
            uncertain=uncertain,
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise WorkflowBridgeError(
            "bridge_invalid_response",
            "Desktop workflow dispatch returned invalid JSON",
            uncertain=True,
        ) from exc
    task_id = payload.get("task_id") if isinstance(payload, dict) else None
    status = payload.get("status") if isinstance(payload, dict) else None
    if not isinstance(task_id, str) or not task_id or status not in ("queued", "already_admitted"):
        raise WorkflowBridgeError(
            "bridge_invalid_response",
            "Desktop workflow dispatch returned an invalid admission receipt",
            uncertain=True,
        )
    return task_id, status


def _read_admitted_entry(admitted: object, gen_key: str) -> tuple[str | None, str | None]:
    if not isinstance(admitted, dict):
        return None, None
    entry = admitted.get(gen_key)
    if isinstance(entry, str) and entry:
        return entry, "dispatched"
    if isinstance(entry, dict):
        task_id = entry.get("task_id")
        state = entry.get("state")
        if isinstance(task_id, str) and task_id and state in ("pending", "dispatched"):
            return task_id, state
    return None, None


def _dispatch_owner_run(rid: str, generation: int, submission_key: str) -> tuple[str, str]:
    state = _state
    if state.mode != "OWNER" or state.owner_pid != os.getpid() or not state.token:
        raise WorkflowBridgeError("bridge_unavailable", "Workflow bridge is stopping")
    if not isinstance(rid, str) or not _ID.fullmatch(rid):
        raise ValueError("Invalid workflow run ID")
    if type(generation) is not int or generation < 0:
        raise ValueError("Invalid workflow generation")
    if not isinstance(submission_key, str) or not 1 <= len(submission_key) <= 128:
        raise ValueError("Invalid workflow submission identity")

    from background_task.workflow_tasks import _attach_chain_settlement_observer, run_workflow
    from models import WorkflowRunRecord
    from utilities.config import cache
    from utilities.workflow_recovery import claim_execution
    from workflow_runtime import close_thread_db_connection, workflow_runtime

    try:
        with _admission_lock:
            if workflow_runtime.is_stopping:
                raise WorkflowBridgeError("runtime_stopping", "Workflow runtime is stopping")

            gen_key = str(generation)
            with cache.transact(), WorkflowRunRecord._meta.database.atomic():
                record = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == rid)
                if record is None:
                    raise LookupError("Workflow run record not found")
                data = deepcopy(record.data) if isinstance(record.data, dict) else {}
                if data.get("_task_agent_submission") != submission_key:
                    raise PermissionError("Workflow submission identity does not match run record")
                current_generation = data.get("feedback_generation", 0)
                if current_generation != generation:
                    raise WorkflowBridgeError("generation_mismatch", "Workflow checkpoint generation changed")
                existing_task_id, existing_state = _read_admitted_entry(data.get("_admitted_generations"), gen_key)
                if existing_task_id is not None:
                    if existing_state == "dispatched":
                        return existing_task_id, "already_admitted"
                    raise WorkflowBridgeError(
                        "admission_uncertain",
                        "Previous workflow admission did not confirm dispatch",
                        uncertain=True,
                    )
                if record.status not in ("RUNNING", "QUEUED"):
                    raise WorkflowBridgeError("invalid_run_state", "Workflow run is not in a dispatchable state")
                if workflow_runtime.is_stopping:
                    raise WorkflowBridgeError("runtime_stopping", "Workflow runtime is stopping")

                task_id = uuid.uuid4().hex
                data["rid"] = record.rid.hex
                data.pop("_bridge_pending", None)
                claim_execution(data)
                admitted = data.get("_admitted_generations")
                claims = dict(admitted) if isinstance(admitted, dict) else {}
                claims[gen_key] = {"task_id": task_id, "state": "pending"}
                data["_admitted_generations"] = claims
                updated = WorkflowRunRecord.update(data=data).where(
                    WorkflowRunRecord.rid == record.rid,
                    WorkflowRunRecord.status == record.status,
                ).execute()
                if not updated:
                    raise WorkflowBridgeError("invalid_run_state", "Workflow run state changed during admission")

            try:
                dispatch_data = deepcopy(data)
                dispatch_data.pop("_admitted_generations", None)
                handle = run_workflow.dispatch_local(dispatch_data, task_id=task_id)
                _attach_chain_settlement_observer(rid, handle, expected_generation=generation)
            except Exception as exc:
                # Release the provisional claim under _admission_lock before any duplicate caller observes it.
                try:
                    with cache.transact(), WorkflowRunRecord._meta.database.atomic():
                        latest = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == rid)
                        if latest is not None and latest.status in ("RUNNING", "QUEUED"):
                            latest_data = deepcopy(latest.data) if isinstance(latest.data, dict) else {}
                            latest_claims = latest_data.get("_admitted_generations")
                            claimed_id, claimed_state = _read_admitted_entry(latest_claims, gen_key)
                            if (
                                isinstance(latest_claims, dict)
                                and claimed_id == task_id
                                and claimed_state == "pending"
                                and not latest_data.get("_active_count", 0)
                            ):
                                latest_claims.pop(gen_key, None)
                                latest_data["_bridge_pending"] = True
                                WorkflowRunRecord.update(data=latest_data).where(
                                    WorkflowRunRecord.rid == latest.rid,
                                    WorkflowRunRecord.status == latest.status,
                                ).execute()
                except Exception as rollback_exc:
                    logger.warning("Failed to release provisional dispatch claim (%s)", type(rollback_exc).__name__)
                raise WorkflowBridgeError("dispatch_failed", "Desktop workflow runtime rejected dispatch") from exc

            # Promote the durable claim to dispatched after local runtime acceptance.
            try:
                with cache.transact(), WorkflowRunRecord._meta.database.atomic():
                    latest = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == rid)
                    if latest is not None and isinstance(latest.data, dict):
                        latest_data = deepcopy(latest.data)
                        latest_claims = latest_data.get("_admitted_generations")
                        claimed_id, _ = _read_admitted_entry(latest_claims, gen_key)
                        if isinstance(latest_claims, dict) and claimed_id == task_id:
                            latest_claims[gen_key] = {"task_id": task_id, "state": "dispatched"}
                            WorkflowRunRecord.update(data=latest_data).where(
                                WorkflowRunRecord.rid == latest.rid,
                            ).execute()
            except Exception as confirm_exc:
                logger.warning("Failed to persist confirmed dispatch state (%s)", type(confirm_exc).__name__)
            return handle.id, "queued"
    finally:
        close_thread_db_connection()


def install_workflow_bridge_routes(app) -> None:
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool

    async def internal_dispatch_workflow(request: Request):
        state = _state
        if state.mode != "OWNER" or state.owner_pid != os.getpid() or not state.token:
            return JSONResponse({"error_code": "bridge_unavailable", "detail": "Workflow bridge unavailable"}, status_code=503)
        try:
            local = bool(request.client and ipaddress.ip_address(request.client.host).is_loopback)
            endpoint_local = bool(request.url.hostname and ipaddress.ip_address(request.url.hostname).is_loopback)
        except ValueError:
            local = endpoint_local = False
        supplied = request.headers.get("authorization", "")
        if (
            not local
            or not endpoint_local
            or request.headers.get("origin")
            or not hmac.compare_digest(supplied.encode("utf-8"), f"Bearer {state.token}".encode("utf-8"))
        ):
            return JSONResponse({"error_code": "bridge_forbidden", "detail": "Forbidden"}, status_code=403)
        try:
            raw = bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw) > 4096:
                    return JSONResponse({"error_code": "invalid_request", "detail": "Request too large"}, status_code=400)
            payload = json.loads(raw)
        except ValueError:
            return JSONResponse({"error_code": "invalid_request", "detail": "Invalid JSON body"}, status_code=400)
        if not isinstance(payload, dict) or set(payload) != {"rid", "generation", "submission_key"}:
            return JSONResponse({"error_code": "invalid_request", "detail": "Invalid dispatch payload"}, status_code=400)
        rid = payload.get("rid")
        generation = payload.get("generation")
        submission_key = payload.get("submission_key")
        if (
            not isinstance(rid, str)
            or not _ID.fullmatch(rid)
            or type(generation) is not int
            or generation < 0
            or not isinstance(submission_key, str)
            or not 1 <= len(submission_key) <= 128
        ):
            return JSONResponse({"error_code": "invalid_request", "detail": "Invalid dispatch arguments"}, status_code=400)
        try:
            task_id, status = await run_in_threadpool(_dispatch_owner_run, rid, generation, submission_key)
        except LookupError:
            return JSONResponse({"error_code": "run_not_found", "detail": "Workflow run record not found"}, status_code=404)
        except PermissionError:
            return JSONResponse({"error_code": "submission_mismatch", "detail": "Workflow submission mismatch"}, status_code=403)
        except WorkflowBridgeError as exc:
            status_code = 409 if exc.code in ("generation_mismatch", "invalid_run_state") else 503
            return JSONResponse({"error_code": exc.code, "detail": str(exc)}, status_code=status_code)
        except Exception as exc:
            logger.error("Unexpected workflow bridge dispatch error (%s)", type(exc).__name__)
            return JSONResponse({"error_code": "dispatch_error", "detail": "Workflow dispatch failed"}, status_code=500)
        return JSONResponse({"status": status, "task_id": task_id})

    # Explicit annotation avoids postponed-annotation resolution of a local import.
    internal_dispatch_workflow.__annotations__["request"] = Request
    app.add_api_route(_PATH, internal_dispatch_workflow, methods=["POST"], include_in_schema=False)
