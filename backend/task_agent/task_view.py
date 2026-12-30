"""Small, dependency-light public projections for task responses."""
from __future__ import annotations

from typing import Any


def compact_task_view(task: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip bulky schemas and internal filesystem paths from public task views."""
    if task is None:
        return None
    view = dict(task)
    snapshot = view.get("config_snapshot")
    if not isinstance(snapshot, dict):
        return view
    compact_snapshot = dict(snapshot)
    if isinstance(compact_snapshot.get("skills"), list):
        compact_snapshot["skills"] = [
            {
                "skill_id": item["skill_id"],
                "version": item["version"],
                "name": item["name"],
                "description": item["description"],
                "bundle_digest": item.get("bundle_digest", ""),
                "allowed_tools": item.get("allowed_tools"),
                "compatibility": item.get("compatibility"),
                "metadata": dict(item.get("metadata") or {}),
                "file_count": item.get("file_count", 0),
                "total_bytes": item.get("total_bytes", 0),
            }
            for item in compact_snapshot["skills"]
            if isinstance(item, dict)
        ]
    if isinstance(compact_snapshot.get("mcp_tools"), list):
        compact_snapshot["mcp_tools"] = [
            {
                "namespaced_name": item["namespaced_name"],
                "server_id": item["server_id"],
                "server_name": item.get("server_name", item["server_id"]),
                "transport": item.get("transport", ""),
                "name": item["name"],
                "title": item.get("title") or item["name"],
                "description": item.get("description", ""),
                "annotations": dict(item.get("annotations") or {}),
                "schema_digest": item.get("schema_digest", ""),
            }
            for item in compact_snapshot["mcp_tools"]
            if isinstance(item, dict)
        ]
    view["config_snapshot"] = compact_snapshot
    return view
