from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from task_agent.client import AppServerProcess


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_observe_clears_reasoning_active_when_reasoning_completes_or_tool_starts(tmp_path: Path) -> None:
    process = AppServerProcess(tmp_path)
    tid = "task-live-1"
    turn = "task-live-1/turn/1"

    process._observe({
        "method": "item/started",
        "params": {"threadId": tid, "turnId": turn, "type": "reasoning", "cycleIndex": 2},
    })
    process._observe({
        "method": "item/reasoning/delta",
        "params": {"threadId": tid, "turnId": turn, "delta": "Inspecting patent tables", "cycleIndex": 2},
    })
    snap = process.live_text(tid)
    assert snap is not None
    assert snap["reasoning_active"] is True
    assert snap["reasoning_complete"] is False

    # Completing reasoning must deactivate live streaming immediately.
    process._observe({
        "method": "item/completed",
        "params": {"threadId": tid, "turnId": turn, "type": "reasoning", "cycleIndex": 2},
    })
    snap = process.live_text(tid)
    assert snap is not None
    assert snap["reasoning_active"] is False
    assert snap["reasoning_complete"] is True

    # Starting a new reasoning cycle activates live streaming again until toolCall or agentMessage starts.
    process._observe({
        "method": "item/started",
        "params": {"threadId": tid, "turnId": turn, "type": "reasoning", "cycleIndex": 3},
    })
    assert process.live_text(tid)["reasoning_active"] is True
    assert process.live_text(tid)["reasoning_complete"] is False

    process._observe({
        "method": "item/started",
        "params": {"threadId": tid, "turnId": turn, "type": "toolCall", "cycleIndex": 3},
    })
    snap = process.live_text(tid)
    assert snap["reasoning_active"] is False
    assert snap["reasoning_complete"] is True

    # Agent message delta also ends live reasoning immediately.
    process._observe({
        "method": "item/started",
        "params": {"threadId": tid, "turnId": turn, "type": "reasoning", "cycleIndex": 4},
    })
    process._observe({
        "method": "item/agentMessage/delta",
        "params": {"threadId": tid, "turnId": turn, "delta": "Summary ready.", "cycleIndex": 4},
    })
    snap = process.live_text(tid)
    assert snap["reasoning_active"] is False
    assert snap["reasoning_complete"] is True


def test_startup_imports_defer_vv_llm_and_workflow_tasks(tmp_path: Path) -> None:
    probe = f"""
import json, sys, time
sys.path.insert(0, {str(BACKEND_ROOT)!r})
t0 = time.perf_counter()
from utilities.config import config, cache
import models
import fastapi_server
from api import user_api, workflow_api, task_agent_api
elapsed_ms = (time.perf_counter() - t0) * 1000
print(json.dumps({{
    "elapsed_ms": round(elapsed_ms, 1),
    "vv_llm_loaded": any(name == "vv_llm" or name.startswith("vv_llm.") for name in sys.modules),
    "vv_agent_loaded": any(name == "vv_agent" or name.startswith("vv_agent.") for name in sys.modules),
    "workflow_tasks_loaded": "background_task.workflow_tasks" in sys.modules,
    "worker_loaded": any(name == "worker" or name.startswith("worker.") for name in sys.modules),
}}))
cache.close()
models.database.close()
config.close()
"""
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    report = json.loads(completed.stdout.strip().splitlines()[-1])
    assert report["vv_llm_loaded"] is False, report
    assert report["vv_agent_loaded"] is False, report
    assert report["workflow_tasks_loaded"] is False, report
    assert report["worker_loaded"] is False, report


def test_task_agent_config_defers_vv_llm_import(tmp_path: Path) -> None:
    probe = f"""
import json, sys, time
sys.path.insert(0, {str(BACKEND_ROOT)!r})
t0 = time.perf_counter()
from task_agent.config import build_model_snapshot
elapsed_ms = (time.perf_counter() - t0) * 1000
print(json.dumps({{
    "elapsed_ms": round(elapsed_ms, 1),
    "vv_llm_loaded": any(name == "vv_llm" or name.startswith("vv_llm.") for name in sys.modules),
}}))
"""
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    report = json.loads(completed.stdout.strip().splitlines()[-1])
    assert report["vv_llm_loaded"] is False, report
