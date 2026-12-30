"""Agent-facing VectorVein control-plane actions.

The control plane deliberately exposes a small intent-oriented surface.  It
keeps the existing TaskAgentService and WorkflowAPI as the single writers and
returns compact projections by default so a model does not need to assemble
raw CRUD calls or scan the product databases.
"""
from __future__ import annotations

import os
import hashlib
import sys
from pathlib import Path
from typing import cast


SYSTEM_SKILL_NAME = "vector-vein-control-plane"
SYSTEM_SKILL_ID = "system_vector_vein_control_plane"
SYSTEM_SKILL_DIR = Path(__file__).resolve().parent / "system_skills" / SYSTEM_SKILL_NAME
SYSTEM_SKILL_FILE = SYSTEM_SKILL_DIR / "SKILL.md"


class ControlPlaneError(ValueError):
    """A deterministic control-plane validation or domain error."""

    def __init__(self, code: str, message: str, *, details: dict[str, object] | None = None):
        self.code = code
        self.details = details or {}
        super().__init__(message)


def system_skill_descriptor() -> dict[str, str]:
    if not SYSTEM_SKILL_FILE.is_file():
        raise FileNotFoundError(f"Missing built-in system Skill: {SYSTEM_SKILL_FILE}")
    return {
        "name": SYSTEM_SKILL_NAME,
        "description": "Operate VectorVein's Task Agent control plane through the bundled control CLI.",
        "location": str(SYSTEM_SKILL_DIR),
    }


def system_skill_snapshot_descriptor() -> dict[str, object]:
    descriptor = system_skill_descriptor()
    content = SYSTEM_SKILL_FILE.read_bytes()
    return {
        "skill_id": SYSTEM_SKILL_ID,
        "version": 1,
        **descriptor,
        "bundle_path": str(SYSTEM_SKILL_DIR),
        "location": str(SYSTEM_SKILL_FILE),
        "bundle_digest": hashlib.sha256(content).hexdigest(),
        "allowed_tools": None,
        "compatibility": None,
        "metadata": {},
        "file_count": 1,
        "total_bytes": len(content),
        "builtin": True,
    }


def system_skill_catalog_entry() -> dict[str, object]:
    descriptor = system_skill_snapshot_descriptor()
    return {
        "skill_id": descriptor["skill_id"],
        "name": descriptor["name"],
        "description": descriptor["description"],
        "enabled": True,
        "version": descriptor["version"],
        "source_kind": "system",
        "builtin": True,
        "locked": True,
        "file_count": descriptor["file_count"],
        "total_bytes": descriptor["total_bytes"],
    }


def cli_invocation_hint() -> str:
    """Return the exact source or packaged CLI invocation for the current host."""
    executable = Path(sys.executable).resolve()
    if executable.stem.casefold() == "vectorveincli":
        if os.name == "nt":
            return f'PowerShell: & "{executable}" --workspace "$PWD" task-agent control head'
        return f'POSIX shell: "{executable}" --workspace "$PWD" task-agent control head'

    script = Path(__file__).resolve().parents[1] / "cli.py"
    if os.name == "nt":
        return f'PowerShell: & "{executable}" "{script}" --workspace "$PWD" task-agent control head'
    return f'POSIX shell: "{executable}" "{script}" --workspace "$PWD" task-agent control head'


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ControlPlaneError("invalid_input", f"{label} must be a JSON object")
    return cast(dict[str, object], value)


def _string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ControlPlaneError("invalid_input", f"{label} must be a non-empty string")
    return value.strip()


def _text(value: object, label: str, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise ControlPlaneError("invalid_input", f"{label} must be text")
    return value


def _list(value: object, label: str, default: list[object] | None = None) -> list[object]:
    if value is None:
        return list(default or [])
    if not isinstance(value, list):
        raise ControlPlaneError("invalid_input", f"{label} must be an array")
    return value


def _limit(value: object, default: int = 20) -> int:
    if value is None:
        return default
    if type(value) is not int or not 1 <= value <= 100:
        raise ControlPlaneError("invalid_input", "limit must be an integer from 1 through 100")
    return value


class ControlPlane:
    """Intent-oriented adapter over the desktop control-plane services."""

    def __init__(self, service, workflow_api):
        self.service = service
        self.workflow_api = workflow_api

    def _skill_catalog(self, search: str = "") -> list[dict[str, object]]:
        values = self.service.list_skills(search)
        system = system_skill_catalog_entry()
        if search and not self._matches(system, search):
            return values
        return [system, *values]

    def head(self) -> dict[str, object]:
        skills = self._skill_catalog()
        servers = self.service.list_mcp_servers()
        profiles = self.service.list_profiles()
        workflows = self._workflow_catalog()
        tasks = self.service.list_tasks(5, offset=0, summary=True)
        process_status = self.service.process.status()
        return {
            "schema_version": "1",
            "runtime": {
                "connected": bool(process_status.get("connected")),
                "protocol_version": process_status.get("protocol_version", ""),
            },
            "counts": {
                "skills": len(skills),
                "mcp_servers": len(servers),
                "agents": len(profiles),
                "workflows": len(workflows),
                "tasks": tasks.get("total", 0),
            },
            "recent_tasks": [self._compact_task(item) for item in tasks.get("tasks", [])],
            "available_actions": [
                "skill.save",
                "skill.import",
                "skill.delete",
                "mcp.save",
                "mcp.test",
                "mcp.tool_enable",
                "mcp.delete",
                "agent.save",
                "workflow.create",
                "workflow.update",
                "workflow.delete",
                "task.list",
                "task.get",
                "task.inspect",
            ],
        }

    def list(self, kind: str, *, search: str = "", limit: int = 20, offset: int = 0, visibility: str = "visible") -> dict[str, object]:
        kind = _string(kind, "kind")
        if type(offset) is not int or offset < 0:
            raise ControlPlaneError("invalid_input", "offset must be a non-negative integer")
        if visibility not in {"visible", "hidden", "all"}:
            raise ControlPlaneError("invalid_input", "visibility must be visible, hidden or all")
        bounded_limit = _limit(limit)
        if not isinstance(search, str) or len(search) > 256:
            raise ControlPlaneError("invalid_input", "search must be at most 256 characters")

        if kind == "skill":
            values = self._skill_catalog(search)
            return {"kind": kind, "items": values[offset:offset + bounded_limit], "total": len(values), "has_more": offset + bounded_limit < len(values)}
        if kind == "mcp":
            values = self.service.list_mcp_servers(search)
            return {"kind": kind, "items": values[offset:offset + bounded_limit], "total": len(values), "has_more": offset + bounded_limit < len(values)}
        if kind == "agent":
            values = self.service.list_profiles()
            values = [item for item in values if self._matches(item, search)]
            return {"kind": kind, "items": values[offset:offset + bounded_limit], "total": len(values)}
        if kind == "workflow":
            values = [item for item in self._workflow_catalog() if self._matches(item, search)]
            return {"kind": kind, "items": values[offset:offset + bounded_limit], "total": len(values)}
        if kind in {"task", "session"}:
            result = self.service.list_tasks(bounded_limit, offset=offset, search=search, summary=True, visibility=visibility)
            total = result.get("total", 0)
            items = result.get("tasks", [])
            return {"kind": kind, "items": items, "total": total, "has_more": isinstance(total, int) and offset + len(items) < total}
        raise ControlPlaneError("unsupported_kind", f"Unsupported control-plane kind: {kind}")

    def get(self, kind: str, identity: str, *, lod: int = 1) -> dict[str, object]:
        kind = _string(kind, "kind")
        identity = _string(identity, "id")
        if type(lod) is not int or lod not in {0, 1, 2}:
            raise ControlPlaneError("invalid_input", "lod must be 0, 1 or 2")

        if kind == "skill":
            if identity == SYSTEM_SKILL_ID:
                return system_skill_catalog_entry()
            return self.service.get_skill(identity)
        if kind == "mcp":
            return self.service.get_mcp_server(identity)
        if kind == "agent":
            return self.service.get_profile(identity)
        if kind == "workflow":
            saved = self._checked(self.workflow_api.get({"wid": identity}))
            return self._workflow_view(saved, lod)
        if kind in {"task", "session"}:
            task = self.service.get_task(identity, cached=True)
            return self._task_view(task, lod)
        raise ControlPlaneError("unsupported_kind", f"Unsupported control-plane kind: {kind}")

    def act(self, operation: str, payload: dict[str, object]) -> tuple[dict[str, object], list[str]]:
        operation = _string(operation, "operation")
        if operation == "skill.save":
            result = self.service.save_skill(payload)
            return result, ["This Skill is available to newly created tasks after it is selected in an Agent profile."]
        if operation == "skill.import":
            result = self.service.import_skill(payload)
            return result, ["The imported Skill is versioned in managed storage. Source files were left unchanged."]
        if operation == "skill.delete":
            self._require_confirmation(payload)
            if payload.get("skill_id") == SYSTEM_SKILL_ID:
                raise ControlPlaneError("builtin_skill", "The built-in system Skill cannot be deleted")
            return self.service.delete_skill(payload), ["Existing task snapshots keep their frozen Skill revision."]
        if operation == "mcp.save":
            if payload.get("env") is not None or payload.get("headers") is not None:
                raise ControlPlaneError(
                    "credential_input_forbidden",
                    "MCP environment and header values must be configured through the desktop credential boundary",
                )
            result = self.service.save_mcp_server(payload)
            return result, ["Run mcp.test before selecting tools. Editing connection settings makes prior discovery stale."]
        if operation == "mcp.test":
            result = self.service.test_mcp_server(payload)
            return result, ["Only enabled, successfully discovered tools can be selected for a new task."]
        if operation == "mcp.tool_enable":
            result = self.service.set_mcp_tool_enabled(payload)
            return result, ["Tool selection changes apply to future task snapshots after the Agent profile is saved."]
        if operation == "mcp.delete":
            self._require_confirmation(payload)
            return self.service.delete_mcp_server(payload), ["Existing task snapshots retain their frozen MCP descriptors."]
        if operation == "agent.save":
            return self.service.save_profile(payload), ["Agent profile changes apply to newly created tasks. Existing task snapshots are immutable."]
        if operation == "workflow.create":
            return self._workflow_create(payload), ["New tasks capture the workflow version and definition digest when the workflow is selected."]
        if operation == "workflow.update":
            return self._workflow_update(payload), ["Existing task snapshots keep their original workflow version. Create a new task to use this update."]
        if operation == "workflow.delete":
            self._require_confirmation(payload)
            wid = _string(payload.get("wid"), "wid")
            if "expected_version" in payload:
                saved = self._checked(self.workflow_api.get({"wid": wid}))
                expected = payload.get("expected_version")
                if type(expected) is not int or expected != int(saved.get("version", 0)):
                    raise ControlPlaneError(
                        "version_conflict",
                        "Workflow version changed. Read it again before deleting.",
                        details={"expected_version": expected, "actual_version": saved.get("version")},
                    )
            return self._checked(self.workflow_api.delete({"wid": wid})), ["Deleted workflows remain unavailable for new Agent selections."]
        if operation in {"task.list", "task.get", "task.inspect"}:
            return self._task_read_action(operation, payload), []
        raise ControlPlaneError("unsupported_operation", f"Unsupported control-plane operation: {operation}")

    def _task_read_action(self, operation: str, payload: dict[str, object]) -> dict[str, object]:
        if operation == "task.list":
            search = payload.get("search", "")
            offset = payload.get("offset", 0)
            visibility = payload.get("visibility", "visible")
            if not isinstance(search, str) or type(offset) is not int or not isinstance(visibility, str):
                raise ControlPlaneError("invalid_input", "search must be text, offset an integer and visibility text")
            return self.list("task", search=search, limit=_limit(payload.get("limit")), offset=offset, visibility=visibility)
        task_id = _string(payload.get("task_id"), "task_id")
        if operation == "task.get":
            lod = payload.get("lod", 1)
            if type(lod) is not int:
                raise ControlPlaneError("invalid_input", "lod must be 0, 1 or 2")
            return self.get("task", task_id, lod=lod)
        request_key = payload.get("request_key")
        if request_key is not None and (not isinstance(request_key, str) or not request_key.strip() or len(request_key) > 512):
            raise ControlPlaneError("invalid_input", "request_key must be a non-empty string of at most 512 characters")
        request = {"task_id": task_id}
        if request_key is not None:
            request["request_key"] = request_key
        return self.service.task_inspector(request)

    def _workflow_create(self, payload: dict[str, object]) -> dict[str, object]:
        data = _object(payload.get("data"), "data")
        self._validate_workflow(data)
        create_payload = {
            "title": _string(payload.get("title"), "title"),
            "brief": _text(payload.get("brief"), "brief"),
            "data": data,
            "language": _text(payload.get("language"), "language", "zh-CN"),
            "images": _list(payload.get("images"), "images"),
            "tags": _list(payload.get("tags"), "tags"),
            "tool_call_data": _object(payload.get("tool_call_data", {}), "tool_call_data"),
        }
        return self._checked(self.workflow_api.create(create_payload))

    def _workflow_update(self, payload: dict[str, object]) -> dict[str, object]:
        wid = _string(payload.get("wid"), "wid")
        saved = self._checked(self.workflow_api.get({"wid": wid}))
        expected = payload.get("expected_version")
        if expected is not None and (type(expected) is not int or expected != int(saved.get("version", 0))):
            raise ControlPlaneError(
                "version_conflict",
                "Workflow version changed. Read it again before updating.",
                details={"expected_version": expected, "actual_version": saved.get("version")},
            )
        data = _object(payload.get("data"), "data")
        self._validate_workflow(data)
        update_payload = {
            "wid": wid,
            "title": _string(payload.get("title", saved.get("title")), "title"),
            "brief": _text(payload.get("brief", saved.get("brief", "")), "brief"),
            "data": data,
            "images": _list(payload.get("images", saved.get("images", [])), "images"),
            "tags": _list(payload.get("tags", [item.get("tid") for item in cast(list[dict[str, object]], saved.get("tags", []))]), "tags"),
            "refresh_tool_data": payload.get("refresh_tool_data", True),
        }
        if type(update_payload["refresh_tool_data"]) is not bool:
            raise ControlPlaneError("invalid_input", "refresh_tool_data must be boolean")
        return self._checked(self.workflow_api.update(update_payload))

    @staticmethod
    def _validate_workflow(data: dict[str, object]) -> None:
        from cli import validate_data

        try:
            validate_data(data)
        except (KeyError, TypeError, ValueError) as error:
            raise ControlPlaneError("invalid_workflow", str(error)) from error

    def _workflow_catalog(self) -> list[dict[str, object]]:
        from .workflows import workflow_catalog

        return cast(list[dict[str, object]], workflow_catalog())

    @staticmethod
    def _workflow_view(saved: dict[str, object], lod: int) -> dict[str, object]:
        if lod == 2:
            return saved
        summary = {key: saved.get(key) for key in ("wid", "title", "brief", "version", "status", "update_time", "tool_call_data")}
        if lod == 0:
            return summary
        data = saved.get("data")
        if isinstance(data, dict):
            summary["definition"] = {
                "node_count": len(data.get("nodes", [])) if isinstance(data.get("nodes"), list) else 0,
                "edge_count": len(data.get("edges", [])) if isinstance(data.get("edges"), list) else 0,
            }
        return summary

    @staticmethod
    def _compact_task(item: dict[str, object]) -> dict[str, object]:
        return {key: item.get(key) for key in ("tid", "title", "status", "agent_id", "project_id", "created_at", "updated_at")}

    @staticmethod
    def _task_view(task: dict[str, object], lod: int) -> dict[str, object]:
        if lod == 2:
            return task
        compact = {"task": task.get("task"), "archived": task.get("archived"), "sync_error": task.get("sync_error"), "recovery_required": task.get("recovery_required")}
        if lod == 0:
            return compact
        compact.update({
            "messages": task.get("messages", [])[-10:] if isinstance(task.get("messages"), list) else [],
            "timeline": task.get("timeline", [])[-20:] if isinstance(task.get("timeline"), list) else [],
            "todos": task.get("todos", []),
            "state": task.get("state", {}),
            "workflow_runs": task.get("workflow_runs", []),
            "mcp_runs": task.get("mcp_runs", []),
        })
        return compact

    @staticmethod
    def _matches(item: dict[str, object], search: str) -> bool:
        if not search:
            return True
        needle = search.casefold()
        return needle in " ".join(str(item.get(key, "")) for key in ("id", "agent_id", "name", "title", "description", "brief", "tid", "goal")).casefold()

    @staticmethod
    def _require_confirmation(payload: dict[str, object]) -> None:
        if payload.get("confirm") is not True:
            raise ControlPlaneError("confirmation_required", "Set confirm=true for destructive control-plane actions")

    @staticmethod
    def _checked(response: dict[str, object]) -> dict[str, object]:
        if response.get("status") != 200:
            raise ControlPlaneError("domain_error", str(response.get("msg", "Control-plane request failed")))
        data = response.get("data")
        return _object(data, "response data")
