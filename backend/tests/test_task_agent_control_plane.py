from __future__ import annotations

from task_agent.control_plane import ControlPlane, ControlPlaneError, system_skill_descriptor


class FakeProcess:
    def status(self):
        return {"connected": False, "protocol_version": ""}


class FakeService:
    def __init__(self):
        self.process = FakeProcess()
        self.saved = []

    def list_skills(self, search=""):
        return [{"skill_id": "skill_one", "name": "One", "description": "first"}]

    def list_mcp_servers(self, search=""):
        return []

    def list_profiles(self):
        return [{"agent_id": "general", "name": "General"}]

    def list_tasks(self, limit=20, offset=0, search="", summary=False, visibility="visible"):
        return {"tasks": [{"tid": "task_one", "title": "One", "status": "COMPLETED"}], "total": 1, "has_more": False}

    def get_skill(self, skill_id):
        return {"skill_id": skill_id, "name": "One"}

    def save_skill(self, payload):
        self.saved.append(("skill.save", payload))
        return {"skill_id": "skill_one", "version": 1}

    def delete_skill(self, payload):
        self.saved.append(("skill.delete", payload))
        return {"deleted": True}

    def get_task(self, task_id, cached=False):
        return {"task": {"tid": task_id, "status": "COMPLETED"}, "messages": [], "timeline": []}

    def task_inspector(self, payload):
        return {"task_id": payload["task_id"], "verified": True}


class FakeWorkflowAPI:
    def __init__(self):
        self.saved = {"wid": "workflow_one", "title": "One", "brief": "", "version": 1, "status": "VALID", "data": {"nodes": [], "edges": []}, "tags": []}

    def get(self, payload):
        return {"status": 200, "data": self.saved}


def test_system_skill_descriptor_points_to_bundled_skill():
    descriptor = system_skill_descriptor()
    assert descriptor["name"] == "vector-vein-control-plane"
    assert descriptor["location"].endswith("vector-vein-control-plane")


def test_head_is_compact_and_lists_control_actions(monkeypatch):
    monkeypatch.setattr("task_agent.workflows.workflow_catalog", lambda: [])
    head = ControlPlane(FakeService(), FakeWorkflowAPI()).head()
    assert head["schema_version"] == "1"
    assert head["counts"]["tasks"] == 1
    assert "skill.save" in head["available_actions"]


def test_write_action_returns_hint_and_requires_confirmation_for_delete():
    plane = ControlPlane(FakeService(), FakeWorkflowAPI())
    result, hints = plane.act("skill.save", {"skill_id": "skill_one", "content": "---\nname: one\ndescription: first\n---\n"})
    assert result["version"] == 1
    assert hints
    try:
        plane.act("skill.delete", {"skill_id": "skill_one"})
    except ControlPlaneError as error:
        assert error.code == "confirmation_required"
    else:
        raise AssertionError("destructive action must require confirmation")


def test_task_reads_use_bounded_lod_and_inspector_action():
    plane = ControlPlane(FakeService(), FakeWorkflowAPI())
    assert plane.get("session", "task_one", lod=1)["timeline"] == []
    assert plane.act("task.inspect", {"task_id": "task_one"})[0]["verified"] is True


def test_mcp_action_keeps_credential_values_out_of_model_input():
    plane = ControlPlane(FakeService(), FakeWorkflowAPI())
    try:
        plane.act("mcp.save", {"server_id": "server_one", "env": {"TOKEN": "secret"}})
    except ControlPlaneError as error:
        assert error.code == "credential_input_forbidden"
    else:
        raise AssertionError("MCP credential values must not cross the Agent control boundary")
