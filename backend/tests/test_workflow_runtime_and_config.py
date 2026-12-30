"""Regression tests for the stdlib in-process workflow runtime, atomic config, legacy cleanup, logging, and bridge."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from typing import Any

from peewee import SqliteDatabase
import pytest


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _fresh_config(tmp_path: Path):
    """Construct an isolated Config instance without touching the process-wide singleton."""
    from utilities.config.config import Config

    instance = object.__new__(Config)
    instance._initialize(config_path=tmp_path / "config.json")
    return instance


def _run_isolated(script: str, cwd: Path, timeout: int = 120) -> str:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("VECTORVEIN_LLM_SETTINGS_FILE", "VECTORVEIN_OUTPUT_DIR", "VECTORVEIN_WORKFLOW_BRIDGE")
    }
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script, str(BACKEND_ROOT)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    return result.stdout


def test_config_atomic_writes_never_truncate_under_concurrency(tmp_path: Path) -> None:
    from utilities.config.config import DEFAULT_CONFIG

    defaults_before = deepcopy(DEFAULT_CONFIG)
    cfg = _fresh_config(tmp_path)
    cfg._save_interval = 0.01
    errors: list[BaseException] = []
    stop_reading = threading.Event()
    read_count = 0

    def reader() -> None:
        nonlocal read_count
        while not stop_reading.is_set():
            try:
                raw = cfg.config_path.read_text(encoding="utf-8")
            except PermissionError:
                if os.name == "nt":
                    time.sleep(0.002)
                    continue
                errors.append(PermissionError("Unexpected PermissionError on non-Windows"))
                return
            except BaseException as exc:
                errors.append(exc)
                return
            try:
                parsed = json.loads(raw)
                assert isinstance(parsed, dict) and parsed.get("data_path") == "./data"
                read_count += 1
            except BaseException as exc:
                errors.append(exc)
                return
            time.sleep(0.001)

    def writer(worker_id: int) -> None:
        try:
            for step in range(40):
                cfg.save("window.x", worker_id * 100 + step)
                cfg.save("window.width", 1200 + step)
                if step % 5 == 0:
                    cfg._save_to_file()
        except BaseException as exc:
            errors.append(exc)

    read_thread = threading.Thread(target=reader, daemon=True)
    write_threads = [threading.Thread(target=writer, args=(idx,)) for idx in range(4)]
    read_thread.start()
    for thread in write_threads:
        thread.start()
    for thread in write_threads:
        thread.join(timeout=15)
    cfg.close()
    stop_reading.set()
    read_thread.join(timeout=5)

    assert not errors, errors
    assert read_count > 0
    assert DEFAULT_CONFIG == defaults_before
    final = json.loads(cfg.config_path.read_text(encoding="utf-8"))
    assert final["data_path"] == "./data"
    assert final["window"]["width"] == 1239
    assert not list(tmp_path.glob("*.tmp"))


def test_config_validates_before_mutating_state_and_anchors_path(tmp_path: Path, monkeypatch) -> None:
    cfg = _fresh_config(tmp_path)
    cfg.save("theme", "dark")
    cfg.close()
    before = cfg.config_path.read_text(encoding="utf-8")

    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    monkeypatch.chdir(other_dir)

    with pytest.raises(TypeError):
        cfg.save("broken", object())

    # Rejected non-serializable value must not poison in-memory state or subsequent saves.
    assert cfg.get("broken") is None
    assert cfg.config_path.read_text(encoding="utf-8") == before
    cfg.save("theme", "light")
    assert json.loads(cfg.config_path.read_text(encoding="utf-8"))["theme"] == "light"
    assert not (other_dir / "config.json").exists()
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("raw", ["", "{broken json", "[]"])
def test_config_fails_closed_on_existing_empty_or_corrupted_file(tmp_path: Path, raw: str) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        _fresh_config(tmp_path)
    # Existing unreadable/corrupted configuration must never be silently overwritten.
    assert config_file.read_text(encoding="utf-8") == raw


def test_workflow_runtime_mutable_payload_isolation_across_blocked_submissions() -> None:
    from workflow_runtime import WorkflowRuntime

    runtime = WorkflowRuntime(max_workers=1)
    runtime.start(max_workers=1)
    gate_entered = threading.Event()
    gate_release = threading.Event()
    observed: list[tuple[str, int]] = []

    @runtime.task(name="test.gate")
    def gate():
        gate_entered.set()
        assert gate_release.wait(5)
        return "gate-done"

    @runtime.task(name="test.record_payload")
    def record_payload(payload: dict):
        observed.append((payload["rid"], payload["value"]))
        return payload["rid"], payload["value"]

    try:
        gate_handle = gate.delay()
        assert gate_entered.wait(5)

        shared = {"rid": "first", "value": 1}
        first = record_payload.delay(shared)
        shared["rid"] = "second"
        shared["value"] = 2
        second = record_payload.delay(shared)

        gate_release.set()
        assert gate_handle.get(timeout=5) == "gate-done"
        assert first.get(timeout=5) == ("first", 1)
        assert second.get(timeout=5) == ("second", 2)
        assert observed == [("first", 1), ("second", 2)]
    finally:
        gate_release.set()
        runtime.stop()


def test_workflow_runtime_nonblocking_retry_avoids_deadlock_with_single_worker() -> None:
    from workflow_runtime import RetryScheduled, TaskSignature, WorkflowRuntime, current_retries

    runtime = WorkflowRuntime(max_workers=1)
    runtime.start(max_workers=1)
    child_done = threading.Event()
    parent_attempts: list[int] = []
    downstream_calls: list[dict] = []

    @runtime.task(name="test.child")
    def child_task():
        time.sleep(0.03)
        child_done.set()
        return "child-ok"

    def parent_step(payload: dict) -> dict:
        attempt = current_retries()
        parent_attempts.append(attempt)
        if attempt == 0:
            child_task.delay()
        if not child_done.is_set():
            raise RetryScheduled(
                task_name="test.parent",
                retry_args=(payload,),
                retry_kwargs={},
                countdown=0.02,
                retries=attempt + 1,
                max_retries=20,
            )
        return {**payload, "child_done": True}

    def downstream_step(payload: dict) -> dict:
        downstream_calls.append(payload)
        return {**payload, "finished": True}

    try:
        handle = runtime.execute_chain(
            (TaskSignature(parent_step), TaskSignature(downstream_step)),
            {"start": True},
        )
        result = handle.get(timeout=5)
        assert result == {"start": True, "child_done": True, "finished": True}
        assert len(parent_attempts) >= 2
        assert len(downstream_calls) == 1
    finally:
        runtime.stop()


def test_workflow_runtime_retry_preserves_bound_kwargs_in_eager_and_async_modes() -> None:
    from workflow_runtime import WorkflowRuntime

    runtime = WorkflowRuntime(max_workers=1)

    @runtime.task(bind=True, name="test.poll_with_kwarg")
    def poll(ctx, data: dict, *, tag: str) -> str:
        if ctx.request.retries == 0:
            ctx.retry(countdown=0.01)
        return f"{data['id']}:{tag}:{ctx.request.retries}"

    with runtime.eager_mode(propagates=True):
        assert runtime.execute_chain((poll.s(tag="alpha"),), {"id": "run"}).get(timeout=2) == "run:alpha:1"

    runtime.start(max_workers=1)
    try:
        assert runtime.execute_chain((poll.s(tag="beta"),), {"id": "run"}).get(timeout=5) == "run:beta:1"
    finally:
        runtime.stop()


def test_workflow_runtime_stop_settles_queued_handles_and_isolates_restarted_generation() -> None:
    from workflow_runtime import RetryScheduled, TaskSignature, WorkflowRuntime

    runtime = WorkflowRuntime(max_workers=1)
    runtime.start(max_workers=1)
    entered = threading.Event()
    release = threading.Event()
    stale_downstream_ran = threading.Event()

    def blocked_step(payload: dict) -> dict:
        entered.set()
        assert release.wait(5)
        return payload

    def stale_downstream(payload: dict) -> dict:
        stale_downstream_ran.set()
        return payload

    @runtime.task(name="test.queued_task")
    def queued_task():
        return "never"

    def retry_forever(payload: dict) -> dict:
        raise RetryScheduled(task_name="test.retry_forever", countdown=30.0, retries=1, max_retries=5)

    active_chain = runtime.execute_chain((TaskSignature(blocked_step), TaskSignature(stale_downstream)), {"id": 1})
    assert entered.wait(5)
    queued_handle = queued_task.delay()
    queued_chain = runtime.execute_chain((TaskSignature(retry_forever),), {"id": 2})

    # Timed-out stop leaves state DRAINING and rejects restart until active work exits.
    assert runtime.stop(timeout=0.05) is False
    assert runtime.state == "DRAINING"
    with pytest.raises(RuntimeError, match="draining"):
        runtime.start(max_workers=1)

    # Every cancelled queued handle must settle immediately instead of hanging forever.
    with pytest.raises(RuntimeError, match="cancelled|stopped"):
        queued_handle.get(timeout=2.0)
    with pytest.raises(RuntimeError, match="cancelled|stopped"):
        queued_chain.get(timeout=2.0)

    release.set()
    with pytest.raises(RuntimeError, match="stopped"):
        active_chain.get(timeout=5.0)
    assert not stale_downstream_ran.is_set()

    # Once drained, restarting creates a fresh generation; old work cannot leak into it.
    assert runtime.stop(timeout=2.0) is True
    assert runtime.state == "STOPPED"
    runtime.start(max_workers=1)
    try:
        assert queued_task.delay().get(timeout=5) == "never"
        assert not stale_downstream_ran.is_set()
    finally:
        runtime.stop()


def test_workflow_runtime_scoped_eager_mode_does_not_leak_across_overlapping_contexts() -> None:
    from workflow_runtime import WorkflowRuntime

    runtime = WorkflowRuntime(max_workers=2)
    barrier = threading.Barrier(2)
    observed: list[tuple[bool, bool]] = []

    def worker(delay: float) -> None:
        with runtime.eager_mode(propagates=False):
            inside = runtime.eager
            barrier.wait(timeout=5)
            time.sleep(delay)
        outside = runtime.eager
        observed.append((inside, outside))

    t1 = threading.Thread(target=worker, args=(0.0,))
    t2 = threading.Thread(target=worker, args=(0.05,))
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    assert observed == [(True, False), (True, False)]
    assert runtime.eager is False


def test_workflow_runtime_rolls_back_leaked_sqlite_transaction_and_reuses_worker(tmp_path: Path, monkeypatch) -> None:
    from workflow_runtime import WorkflowRuntime

    db = SqliteDatabase(str(tmp_path / "worker_tx.db"), pragmas={"journal_mode": "wal", "busy_timeout": 5000})
    db.execute_sql("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    db.close()
    monkeypatch.setitem(sys.modules, "models.base", SimpleNamespace(database=db))

    runtime = WorkflowRuntime(max_workers=1)
    runtime.start(max_workers=1)
    try:
        def leak_tx() -> None:
            db.connect(reuse_if_open=True)
            db.begin()
            db.execute_sql("INSERT INTO items (name) VALUES (?)", ("uncommitted",))
            raise RuntimeError("boom inside leaked transaction")

        def reuse_worker() -> list[tuple]:
            db.connect(reuse_if_open=True)
            assert not db.in_transaction()
            db.execute_sql("INSERT INTO items (name) VALUES (?)", ("committed",))
            return db.execute_sql("SELECT name FROM items").fetchall()

        f1 = runtime.submit_callable(leak_tx)
        with pytest.raises(RuntimeError, match="leaked transaction"):
            f1.result(timeout=5)

        f2 = runtime.submit_callable(reuse_worker)
        assert f2.result(timeout=5) == [("committed",)]
    finally:
        runtime.stop()
        if not db.is_closed():
            db.close()


def test_batch_tasks_catches_base_exception_without_omitting_node(monkeypatch) -> None:
    from background_task import workflow_tasks
    from utilities.workflow import Workflow
    from utilities.workflow_errors import WorkflowExecutionError
    from worker.tasks import task

    persisted: list[dict] = []
    monkeypatch.setattr(Workflow, "report_workflow_status", lambda self, *args: persisted.append(deepcopy(self.data)) or True)
    monkeypatch.setattr(Workflow, "report_node_status", lambda *args: True)

    @task
    def exiting_node(data, node_id):
        raise SystemExit(2)

    @task
    def ok_node(data, node_id):
        wf = Workflow(data)
        wf.update_node_field_value(node_id, "output", "ok")
        return wf.data

    monkeypatch.setattr(workflow_tasks, "task_functions", {"test": {"exit": exiting_node, "ok": ok_node}})
    data = {
        "rid": "run-batch-exit",
        "wid": "wf-batch-exit",
        "edges": [],
        "nodes": [
            {"id": "bad", "type": "Test", "category": "tools", "data": {"task_name": "test.exit", "template": {"output": {"value": ""}}}},
            {"id": "good", "type": "Test", "category": "tools", "data": {"task_name": "test.ok", "template": {"output": {"value": ""}}}},
        ],
    }
    tasks = [{"node_id": "bad", "task_name": "test.exit"}, {"node_id": "good", "task_name": "test.ok"}]
    with pytest.raises(WorkflowExecutionError):
        workflow_tasks.batch_tasks.run(data, tasks)
    assert len(persisted) == 1
    assert persisted[0]["failures"][0]["node_id"] == "bad"
    assert persisted[0]["failures"][0]["exception_type"] == "SystemExit"


def test_cleanup_legacy_celery_artifacts_verifies_schema_bounds_read_and_preserves_user_files(tmp_path: Path) -> None:
    from workflow_runtime import cleanup_legacy_celery_artifacts

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app_root = tmp_path / "app"
    app_root.mkdir()

    # Valid legacy Celery SQLite schemas (main DB + clean WAL) + Celery '-' file.
    with closing(sqlite3.connect(data_dir / "celerybroker.sqlite")) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE kombu_queue (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute(
            "CREATE TABLE kombu_message (id INTEGER PRIMARY KEY, visible INTEGER, timestamp TEXT, "
            "payload TEXT NOT NULL, version INTEGER NOT NULL, queue_id INTEGER)"
        )
        conn.commit()
    with closing(sqlite3.connect(data_dir / "celeryresults.sqlite")) as conn:
        conn.execute("CREATE TABLE celery_taskmeta (id INTEGER PRIMARY KEY, task_id TEXT, status TEXT, result BLOB)")
        conn.commit()

    user_db = data_dir / "my_database.db"
    user_db.write_bytes(b"important-user-data")
    celery_dash = app_root / "-"
    celery_dash.write_text(
        "[2026-12-20 21:44:57,564: INFO/MainProcess] [Celery Worker] Connected to celerybroker.sqlite\n",
        encoding="utf-8",
    )

    removed = cleanup_legacy_celery_artifacts(data_dir, app_root)
    assert {p.name for p in removed} >= {"celerybroker.sqlite", "celeryresults.sqlite", "-"}
    assert user_db.read_bytes() == b"important-user-data"
    assert not (data_dir / "celerybroker.sqlite").exists()
    assert not (data_dir / "celeryresults.sqlite").exists()
    assert not celery_dash.exists()

    # Empty SQLite DB or unrelated/wrong-column schema under legacy filename must NEVER be deleted.
    with closing(sqlite3.connect(data_dir / "celerybroker.sqlite")) as conn:
        conn.execute("CREATE TABLE empty_probe (id INTEGER PRIMARY KEY)")
        conn.execute("DROP TABLE empty_probe")
        conn.commit()
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert (data_dir / "celerybroker.sqlite").exists()
    (data_dir / "celerybroker.sqlite").unlink()

    with closing(sqlite3.connect(data_dir / "celerybroker.sqlite")) as conn:
        conn.execute(
            "CREATE TABLE kombu_queue (id INTEGER PRIMARY KEY, name TEXT, "
            "user_notes TEXT GENERATED ALWAYS AS (upper(name)) STORED)"
        )
        conn.commit()
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert (data_dir / "celerybroker.sqlite").exists()
    (data_dir / "celerybroker.sqlite").unlink()

    with closing(sqlite3.connect(data_dir / "celerybroker.sqlite")) as conn:
        conn.execute("CREATE TABLE kombu_queue (id INTEGER PRIMARY KEY, name TEXT, user_notes TEXT)")
        conn.commit()
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert (data_dir / "celerybroker.sqlite").exists()
    (data_dir / "celerybroker.sqlite").unlink()

    with closing(sqlite3.connect(data_dir / "celerybroker.sqlite")) as conn:
        conn.execute("CREATE TABLE kombu_queue (id INTEGER PRIMARY KEY, custom_col TEXT)")
        conn.commit()
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert (data_dir / "celerybroker.sqlite").exists()
    (data_dir / "celerybroker.sqlite").unlink()

    with closing(sqlite3.connect(data_dir / "celerybroker.sqlite")) as conn:
        conn.execute("CREATE TABLE user_custom_notes (id INTEGER PRIMARY KEY, body TEXT)")
        conn.commit()
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert (data_dir / "celerybroker.sqlite").exists()

    # An in-use Celery SQLite database on Windows must not have its sidecars deleted.
    if os.name == "nt":
        in_use_db = data_dir / "celeryresults.sqlite"
        in_use_wal = data_dir / "celeryresults.sqlite-wal"
        with closing(sqlite3.connect(in_use_db)) as open_conn:
            open_conn.execute("CREATE TABLE celery_taskmeta (id INTEGER PRIMARY KEY, task_id TEXT, status TEXT, result BLOB)")
            open_conn.commit()
            in_use_wal.write_bytes(b"active-wal")
            assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
            assert in_use_db.exists() and in_use_wal.exists()
        in_use_wal.unlink()
        removed_after = cleanup_legacy_celery_artifacts(data_dir, app_root)
        assert in_use_db in removed_after
        assert not in_use_db.exists()
        assert not (data_dir / "celeryresults.sqlite-shm").exists()

    # Real Celery 5.x banner header in '-' is also recognized and removed.
    celery_dash.write_text(
        "\n -------------- celery@DESKTOP-HOST v5.7.0 (emerald-rush)\n"
        "--- ***** -----\n"
        "- *** --- * --- app: vectorvein_tasks:0x1234\n"
        "- ** ---------- transport: sqla+sqlite:///data/celerybroker.sqlite\n",
        encoding="utf-8",
    )
    removed_banner = cleanup_legacy_celery_artifacts(data_dir, app_root)
    assert celery_dash in removed_banner
    assert not celery_dash.exists()

    # Empty or unrelated '-' file must NEVER be deleted automatically.
    celery_dash.write_bytes(b"")
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert celery_dash.exists()

    celery_dash.write_text("unrelated user content\n", encoding="utf-8")
    assert cleanup_legacy_celery_artifacts(data_dir, app_root) == []
    assert celery_dash.read_text(encoding="utf-8") == "unrelated user content\n"


def test_log_server_drains_large_backlog_without_stderr_and_isolates_instances(tmp_path: Path, monkeypatch) -> None:
    from utilities.general.print_utils import LogServer

    log_dir_a = tmp_path / "logs_a"
    log_dir_b = tmp_path / "logs_b"
    monkeypatch.setattr(sys, "stderr", None)
    server_a = LogServer(log_path=log_dir_a)
    server_b = LogServer(log_path=log_dir_b)
    try:
        for i in range(650):
            server_a.log_queue.append(("warning" if i % 10 == 0 else "info", f"[A] line-{i}"))
        server_b.log_queue.append(("error", "[B] isolated-error"))
        server_a.start()
        server_b.start()
    finally:
        server_a.stop(timeout=5.0)
        server_b.stop(timeout=5.0)

    log_a = log_dir_a / "vector-vein.log"
    log_b = log_dir_b / "vector-vein.log"
    content_a = log_a.read_text(encoding="utf-8")
    content_b = log_b.read_text(encoding="utf-8")
    assert "[A] line-0" in content_a
    assert "[A] line-649" in content_a
    assert "[B] isolated-error" not in content_a
    assert "[B] isolated-error" in content_b
    assert not (tmp_path / "-").exists()
    # On Windows, unlinking succeeds only after file handlers are properly closed.
    log_a.unlink()
    log_b.unlink()


def test_uvicorn_fastapi_starts_with_stdout_and_stderr_none(tmp_path: Path) -> None:
    script = r'''
import sys
import httpx
sys.path.insert(0, sys.argv[1])
from models import create_tables, database
from utilities.config import cache, config
create_tables()

orig_out, orig_err = sys.stdout, sys.stderr
sys.stdout = None
sys.stderr = None
server = None
try:
    from fastapi_server import FastAPIServer
    server = FastAPIServer(host="127.0.0.1", port=0)
    server.start()
    response = httpx.get(f"http://127.0.0.1:{server.actual_port}/health", timeout=5.0, trust_env=False)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert "workflow_runtime" in payload["services"]
finally:
    if server is not None:
        server.stop()
    sys.stdout, sys.stderr = orig_out, orig_err
    cache.close()
    database.close()
    config.close()
print("windowed fastapi ok")
'''
    assert "windowed fastapi ok" in _run_isolated(script, tmp_path)


@pytest.mark.parametrize("max_workers", [1, 2])
def test_async_nested_human_feedback_wakes_parent_and_survives_cache_eviction(tmp_path: Path, max_workers: int) -> None:
    script = f'''
import sys
import time
from copy import deepcopy
sys.path.insert(0, sys.argv[1])
from models import Workflow as Model, WorkflowRunRecord, create_tables, database
from utilities.config import cache, config
from utilities.workflow import Workflow
from utilities.workflow_timeline import reset_run, initialize_timeline
from worker.tasks import task
from background_task import workflow_tasks as runner
from workflow_runtime import workflow_runtime
from api.workflow_api import WorkflowAPI

create_tables()
workflow_runtime.configure(eager=False)
workflow_runtime.start(max_workers={max_workers})
after_calls = []

@task
def parent_after(data, node_id):
    after_calls.append(node_id)
    wf = Workflow(data)
    wf.update_node_field_value(node_id, "output", "parent-completed")
    return wf.data

runner.task_functions["async_fb_test"] = {{"parent_after": parent_after}}

def feedback_node(identity):
    return {{"id": identity, "type": "HumanFeedback", "category": "controlFlows",
             "data": {{"task_name": "control_flows.human_feedback",
                      "template": {{"hint_message": {{"value": "Review child"}},
                                   "human_input": {{"value": ""}},
                                   "output": {{"value": "", "is_output": True}}}}}}}}

child_model = Model.create(title="async child", data={{"nodes": [feedback_node("child-fb")], "edges": []}})
selector = {{"id": "selector", "type": "WorkflowSelector", "category": "controlFlows", "data": {{
    "task_name": "control_flows.workflow_selector",
    "template": {{"input": {{"value": "go"}}, "template": {{"value": ""}}, "llm_model": {{"value": ""}},
                 "workflow_ids": {{"value": [{{"id": child_model.wid.hex}}]}},
                 "output": {{"value": "", "is_output": True}}}}}}}}
after = {{"id": "after", "type": "Test", "category": "tools", "data": {{
    "task_name": "async_fb_test.parent_after",
    "template": {{"hint_message": {{"value": ""}}, "output": {{"value": "", "is_output": True}}}}}}}}
parent_def = {{"nodes": [selector, after],
              "edges": [{{"source": "selector", "target": "after", "sourceHandle": "output", "targetHandle": "hint_message"}}]}}
parent_model = Model.create(title="async parent", data=deepcopy(parent_def))
parent_data = deepcopy(parent_def)
reset_run(parent_data)
parent_record = WorkflowRunRecord.create(workflow=parent_model, data=parent_data, status="RUNNING")
parent_data.update(rid=parent_record.rid.hex, wid=parent_model.wid.hex)
parent_record.data = parent_data
parent_record.save()
initialize_timeline(parent_data)

def wait_status(rid, expected, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rec = WorkflowRunRecord.get_by_id(rid)
        if rec.status == expected:
            return rec
        assert rec.status != "FAILED", rec.data
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {{rid}} to reach {{expected}}; got {{WorkflowRunRecord.get_by_id(rid).status}}")

try:
    runner.run_workflow.delay(parent_data)
    paused_parent = wait_status(parent_record.rid, "PAUSED")
    child_rid = paused_parent.data["pending_feedback_runs"][0]
    wait_status(child_rid, "PAUSED")

    # Simulate total diskcache eviction while both parent and child are paused.
    cache.clear()

    res = WorkflowAPI().resume({{"rid": child_rid, "human_feedback_nodes": [{{"node_id": "child-fb", "content": "approved"}}]}})
    assert res["status"] == 200, res
    wait_status(child_rid, "FINISHED")
    finished_parent = wait_status(parent_record.rid, "FINISHED")
    assert after_calls == ["after"], after_calls
    assert next(n for n in finished_parent.data["nodes"] if n["id"] == "after")["data"]["template"]["output"]["value"] == "parent-completed"
    print("async nested feedback ok")
finally:
    workflow_runtime.stop(timeout=5.0)
    cache.close()
    database.close()
    config.close()
'''
    assert "async nested feedback ok" in _run_isolated(script, tmp_path)


def test_workflow_bridge_exclusive_admission_submission_auth_and_invalid_fail_closed(tmp_path: Path) -> None:
    script = r'''
import json
import os
import sys
import threading
import time
from copy import deepcopy
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
sys.path.insert(0, sys.argv[1])
from models import Workflow as Model, WorkflowRunRecord, create_tables, database
from utilities.config import cache, config
from utilities.workflow_timeline import reset_run
from task_agent import workflow_bridge
from workflow_runtime import DispatchReceipt, workflow_runtime
from background_task import workflow_tasks as runner

create_tables()
workflow_runtime.configure(eager=False)
workflow_runtime.start(max_workers=2)

try:
    workflow_bridge.start_workflow_bridge("http://127.0.0.1:8787")
    assert workflow_bridge._ENV not in os.environ
    env = workflow_bridge.workflow_bridge_env()
    token = json.loads(env[workflow_bridge._ENV])["token"]

    app = FastAPI()
    workflow_bridge.install_workflow_bridge_routes(app)
    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1234))

    model = Model.create(title="bridge test", data={"nodes": [], "edges": []})
    data = {"nodes": [], "edges": []}
    reset_run(data)
    data["_task_agent_submission"] = "sub-1"
    data["feedback_generation"] = 0
    record = WorkflowRunRecord.create(workflow=model, data=data, status="RUNNING")
    data.update(rid=record.rid.hex, wid=model.wid.hex)
    record.data = data
    record.save()

    # Auth, origin, loopback, payload, and submission identity enforcement.
    assert client.post(workflow_bridge._PATH, json={"rid": record.rid.hex, "generation": 0, "submission_key": "sub-1"}).status_code == 403
    assert client.post(
        workflow_bridge._PATH,
        headers={"Authorization": f"Bearer {token}", "Origin": "http://evil.example"},
        json={"rid": record.rid.hex, "generation": 0, "submission_key": "sub-1"},
    ).status_code == 403
    assert client.post(
        workflow_bridge._PATH,
        headers={"Authorization": f"Bearer {token}"},
        json={"rid": record.rid.hex, "generation": 0, "submission_key": "wrong-sub"},
    ).status_code == 403
    assert client.post(
        workflow_bridge._PATH,
        headers={"Authorization": f"Bearer {token}"},
        json={"rid": record.rid.hex, "generation": 1, "submission_key": "sub-1"},
    ).status_code == 409

    # Concurrent authenticated dispatches of the same generation must admit execution EXACTLY ONCE.
    dispatched = []
    barrier = threading.Barrier(2)
    responses = []
    def fake_dispatch(payload, *, task_id=None):
        dispatched.append((payload["rid"], task_id))
        return runner.TaskHandle(task_id=task_id)

    with patch.object(runner.run_workflow, "dispatch_local", side_effect=fake_dispatch):
        def call_bridge():
            barrier.wait(timeout=5)
            resp = client.post(
                workflow_bridge._PATH,
                headers={"Authorization": f"Bearer {token}"},
                json={"rid": record.rid.hex, "generation": 0, "submission_key": "sub-1"},
            )
            responses.append((resp.status_code, resp.json()))
        threads = [threading.Thread(target=call_bridge) for _ in range(2)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=10)

    assert all(code == 200 for code, _ in responses), responses
    assert len(dispatched) == 1, dispatched
    statuses = sorted(body["status"] for _, body in responses)
    assert statuses == ["already_admitted", "queued"], responses
    task_ids = {body["task_id"] for _, body in responses}
    assert len(task_ids) == 1

    # Non-dispatchable run states (STOPPING / PAUSED / FINISHED) are rejected with 409.
    for blocked_status in ("STOPPING", "PAUSED", "FINISHED"):
        bad_data = {"nodes": [], "edges": [], "_task_agent_submission": "sub-2", "feedback_generation": 0}
        bad_rec = WorkflowRunRecord.create(workflow=model, data=bad_data, status=blocked_status)
        resp = client.post(
            workflow_bridge._PATH,
            headers={"Authorization": f"Bearer {token}"},
            json={"rid": bad_rec.rid.hex, "generation": 0, "submission_key": "sub-2"},
        )
        assert resp.status_code == 409, (blocked_status, resp.status_code, resp.text)

    # DispatchReceipt fails loudly on .get() instead of hanging.
    receipt = DispatchReceipt(task_id="abc")
    try:
        receipt.get(timeout=0.1)
    except RuntimeError:
        pass
    else:
        raise AssertionError("DispatchReceipt.get() must raise")

    # Malformed inherited bridge env must fail closed (INVALID), never fall back to standalone local execution.
    os.environ[workflow_bridge._ENV] = "{malformed"
    mode = workflow_bridge.consume_inherited_workflow_bridge()
    assert mode == "INVALID"
    assert workflow_bridge._ENV not in os.environ
    assert workflow_bridge.is_workflow_bridge_invalid() is True
    try:
        runner.run_workflow.delay(data)
    except RuntimeError as exc:
        assert "invalid" in str(exc).lower()
    else:
        raise AssertionError("Invalid bridge config must fail closed")

    print("workflow bridge ok")
finally:
    workflow_bridge.stop_workflow_bridge()
    workflow_runtime.stop(timeout=5.0)
    cache.close()
    database.close()
    config.close()
'''
    assert "workflow bridge ok" in _run_isolated(script, tmp_path)


def test_guarded_execution_releases_active_lease_on_checkpoint_failure(tmp_path: Path) -> None:
    script = r'''
import sys
sys.path.insert(0, sys.argv[1])
from models import Workflow as Model, WorkflowRunRecord, create_tables, database
from utilities.config import cache, config
from utilities.workflow_stopping import guarded_execution, get_active_count, request_stop

create_tables()
model = Model.create(title="lease test", data={"nodes": [], "edges": []})
record = WorkflowRunRecord.create(workflow=model, data={"nodes": [], "edges": []}, status="RUNNING")
data = {"rid": record.rid.hex, "wid": model.wid.hex, "nodes": [], "edges": []}
record.data = data
record.save()

@guarded_execution
def return_unserializable(workflow_data):
    # Object cannot be JSON-serialized into SQLite JSONField during checkpoint save.
    return {**workflow_data, "unserializable": object()}

try:
    return_unserializable(data)
except TypeError:
    pass
else:
    raise AssertionError("Checkpoint serialization failure must propagate")

latest = WorkflowRunRecord.get_by_id(record.rid)
assert get_active_count(latest, record.rid.hex) == 0
assert request_stop(record.rid.hex).status == "STOPPED"
cache.close()
database.close()
config.close()
print("lease release ok")
'''
    assert "lease release ok" in _run_isolated(script, tmp_path)


def test_main_server_shutdown_fault_isolation_and_startup_race(monkeypatch) -> None:
    import main as main_module
    import knowledge_base as knowledge_base_module
    import models as models_module
    import task_agent.service as task_agent_service_module
    import workflow_runtime as workflow_runtime_module

    server: Any = object.__new__(main_module.MainServer)
    server._lifecycle_lock = threading.Lock()
    server._stop_event = threading.Event()
    server._terminated_event = threading.Event()
    server._terminate_thread = None
    server._terminating = False
    server._startup_thread = None

    events: list[str] = []

    def fail_stop():
        events.append("api_server_fail")
        raise RuntimeError("injected api stop failure")

    server.desktop_window = SimpleNamespace(stop=lambda: events.append("desktop_window"))
    server.workflow_scheduler = SimpleNamespace(stop=lambda: events.append("workflow_scheduler"))
    server.api_server = SimpleNamespace(stop=fail_stop)
    server.static_file_server = SimpleNamespace(shutdown=lambda: events.append("static_file_server"))
    server.shortcuts_listener = SimpleNamespace(stop=lambda: events.append("shortcuts_listener"))
    server.ws_server = SimpleNamespace(stop=lambda: events.append("ws_server"))
    server.log_server = SimpleNamespace(stop=lambda: events.append("log_server"))
    server.window = object()

    monkeypatch.setattr(task_agent_service_module, "stop_task_agent_service", lambda: events.append("task_agent"))
    monkeypatch.setattr(
        workflow_runtime_module.workflow_runtime,
        "stop",
        lambda timeout=5.0: (events.append("workflow_runtime"), True)[1],
    )
    monkeypatch.setattr(knowledge_base_module, "stop_knowledge_service", lambda: events.append("knowledge_service"))
    monkeypatch.setattr(main_module.config, "close", lambda: events.append("config"))
    monkeypatch.setattr(main_module.cache, "close", lambda: events.append("cache"))
    monkeypatch.setattr(models_module.database, "is_closed", lambda: False)
    monkeypatch.setattr(models_module.database, "close", lambda: events.append("database"))

    # Simulate background startup attempting to register a service after terminate() begins.
    server.terminate()
    resurrected: list[str] = []
    server._run_if_active("late service", lambda: resurrected.append("started"))
    assert not resurrected
    assert events == [
        "desktop_window",
        "task_agent",
        "workflow_scheduler",
        "api_server_fail",
        "workflow_runtime",
        "knowledge_service",
        "static_file_server",
        "shortcuts_listener",
        "ws_server",
        "log_server",
        "config",
        "cache",
        "database",
    ]
    assert server.window is None


def test_workflow_runtime_concurrent_submit_and_shutdown_never_deadlocks() -> None:
    """Reproduce and prove absence of ABBA lock inversion between submit() and shutdown()."""
    from workflow_runtime import WorkflowRuntime

    for _ in range(10):
        runtime = WorkflowRuntime(max_workers=1)
        runtime.start(max_workers=1)
        entered = threading.Event()
        release = threading.Event()

        def blocker():
            entered.set()
            release.wait(2.0)
            return "done"

        f0 = runtime.submit_callable(blocker)
        assert entered.wait(2.0)
        queued = [runtime.submit_callable(lambda: "q") for _ in range(4)]

        stop_done = threading.Event()
        submit_done = threading.Event()

        def producer():
            for _ in range(25):
                try:
                    runtime.submit_callable(lambda: "late")
                except RuntimeError:
                    break
            submit_done.set()

        def stopper():
            runtime.stop(timeout=0.05)
            stop_done.set()

        t_prod = threading.Thread(target=producer)
        t_stop = threading.Thread(target=stopper)
        t_prod.start()
        t_stop.start()
        assert stop_done.wait(3.0), "shutdown deadlocked against concurrent submission"
        assert submit_done.wait(3.0), "producer deadlocked against shutdown"
        release.set()
        f0.result(timeout=3.0)
        runtime.stop(timeout=2.0)
        assert all(f.done() for f in queued)


def test_workflow_runtime_batch_rejects_stopped_and_propagates_scoped_eager_and_chain_signatures() -> None:
    from workflow_runtime import TaskSignature, WorkflowRuntime

    runtime = WorkflowRuntime(max_workers=1)
    runtime.start(max_workers=1)

    # Async chain snapshots mutable signature args/kwargs at submission time.
    entered = threading.Event()
    release = threading.Event()

    def gate(data):
        entered.set()
        assert release.wait(5)
        return data

    def inspect_sig(data, mutable_arg, *, mutable_kw):
        return (mutable_arg["v"], mutable_kw["k"])

    arg_dict = {"v": "original-arg"}
    kw_dict = {"k": "original-kw"}
    handle = runtime.execute_chain(
        (TaskSignature(gate), TaskSignature(inspect_sig, args=(arg_dict,), kwargs={"mutable_kw": kw_dict})),
        {"ok": True},
    )
    assert entered.wait(5)
    arg_dict["v"] = "mutated-arg"
    kw_dict["k"] = "mutated-kw"
    release.set()
    assert handle.get(timeout=5) == ("original-arg", "original-kw")

    # Scoped eager_mode propagates into parallel batch worker threads.
    with runtime.eager_mode(propagates=True):
        outcomes = runtime.run_node_batch(lambda item: (item, runtime.eager), ["a", "b"])
        assert [(item, res, exc) for item, res, exc in outcomes] == [
            ("a", ("a", True), None),
            ("b", ("b", True), None),
        ]

    # Stopped runtime refuses non-eager run_node_batch instead of spawning a temporary pool.
    runtime.stop(timeout=2.0)
    with pytest.raises(RuntimeError, match="stopping"):
        runtime.run_node_batch(lambda item: item, ["a"])


def test_conditional_skipped_node_does_not_abort_downstream_on_finish(tmp_path: Path) -> None:
    script = r'''
import sys
import time
from copy import deepcopy
sys.path.insert(0, sys.argv[1])
from models import Workflow as Model, WorkflowRunRecord, create_tables, database
from utilities.config import cache, config
from utilities.workflow_timeline import reset_run, initialize_timeline, update_timeline
from worker.tasks import task
from background_task import workflow_tasks as runner
from workflow_runtime import workflow_runtime

create_tables()
workflow_runtime.configure(eager=False)
workflow_runtime.start(max_workers=2)

@task
def mark_skip(data, node_id):
    data.setdefault("skipped_nodes", []).extend(["skipped-node", "skipped-child"])
    update_timeline(data, "skipped-node", "SKIPPED")
    update_timeline(data, "skipped-child", "SKIPPED")
    return data

@task
def should_skip(data, node_id):
    raise AssertionError("skipped node must not run")

runner.task_functions["skip_test"] = {"mark_skip": mark_skip, "should_skip": should_skip}
definition = {
    "nodes": [
        {"id": "first", "type": "Test", "category": "tools", "data": {"task_name": "skip_test.mark_skip", "template": {"output": {"value": ""}}}},
        {"id": "skipped-node", "type": "Test", "category": "tools", "data": {"task_name": "skip_test.should_skip", "template": {"input": {"value": ""}, "output": {"value": ""}}}},
        {"id": "skipped-child", "type": "Test", "category": "tools", "data": {"task_name": "skip_test.should_skip", "template": {"input": {"value": ""}}}},
    ],
    "edges": [
        {"source": "first", "sourceHandle": "output", "target": "skipped-node", "targetHandle": "input"},
        {"source": "skipped-node", "sourceHandle": "output", "target": "skipped-child", "targetHandle": "input"},
    ],
}
model = Model.create(title="skip chain", data=deepcopy(definition))
data = deepcopy(definition)
reset_run(data)
record = WorkflowRunRecord.create(workflow=model, data=data, status="RUNNING")
data.update(rid=record.rid.hex, wid=model.wid.hex)
record.data = data
record.save()
initialize_timeline(data)

try:
    runner.run_workflow.delay(data)
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        saved = WorkflowRunRecord.get_by_id(record.rid)
        if saved.status == "FINISHED":
            break
        assert saved.status != "FAILED", saved.data
        time.sleep(0.05)
    saved = WorkflowRunRecord.get_by_id(record.rid)
    assert saved.status == "FINISHED", saved.status
    assert saved.data["node_timeline"]["skipped-node"]["status"] == "SKIPPED"
    assert saved.data["node_timeline"]["skipped-child"]["status"] == "SKIPPED"
    assert saved.data.get("skipped_nodes") == ["skipped-node", "skipped-child"], saved.data.get("skipped_nodes")
    print("skip chain finished ok")
finally:
    workflow_runtime.stop(timeout=5.0)
    cache.close()
    database.close()
    config.close()
'''
    assert "skip chain finished ok" in _run_isolated(script, tmp_path)


def test_config_utf8_bom_and_windows_last_error_isolation(tmp_path: Path) -> None:
    from utilities.upgrade_backup import UpgradeBackupError, ensure_workspace_v1_upgrade_backup

    bom_dir = tmp_path / "bom_valid"
    bom_dir.mkdir()
    (bom_dir / "config.json").write_bytes(b'\xef\xbb\xbf{"data_path": "./custom_data", "theme": "dark"}\n')
    assert ensure_workspace_v1_upgrade_backup(bom_dir) is None
    cfg = _fresh_config(bom_dir)
    assert cfg.get("data_path") == "./custom_data"
    assert cfg.get("theme") == "dark"
    cfg.save("theme", "light")
    cfg.close()
    # Programmatic atomic writes emit BOM-less UTF-8.
    assert not (bom_dir / "config.json").read_bytes().startswith(b"\xef\xbb\xbf")

    bom_empty_dir = tmp_path / "bom_empty"
    bom_empty_dir.mkdir()
    (bom_empty_dir / "config.json").write_bytes(b"\xef\xbb\xbf")
    with pytest.raises(ValueError):
        _fresh_config(bom_empty_dir)
    with pytest.raises(UpgradeBackupError):
        ensure_workspace_v1_upgrade_backup(bom_empty_dir)

    if os.name == "nt":
        import ctypes
        from utilities.config.config import _replace_durable

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetLastError(183)  # ERROR_ALREADY_EXISTS stale thread error
        with pytest.raises(FileNotFoundError) as err:
            _replace_durable(tmp_path / "missing-src", tmp_path / "missing-dst")
        assert err.value.winerror == 2


def test_workflow_runtime_initial_stop_race_raises_and_mid_batch_stop_awaits_inflight(monkeypatch) -> None:
    from workflow_runtime import TaskSignature, WorkflowRuntime

    # 1. Initial submit_runtime_task and execute_chain must raise synchronously on stop race.
    rt = WorkflowRuntime(max_workers=1)
    rt.start(max_workers=1)

    @rt.task(name="test.stop_race_task")
    def sample():
        return "ok"

    orig_ensure = rt._ensure_generation_locked

    def flip_stop():
        gen = orig_ensure()
        gen.stop_event.set()
        return gen

    monkeypatch.setattr(rt, "_ensure_generation_locked", flip_stop)
    try:
        with pytest.raises(RuntimeError, match="stopping"):
            sample.dispatch_local()
        with pytest.raises(RuntimeError, match="stopping"):
            rt.execute_chain((TaskSignature(lambda x: x),), {"a": 1})
    finally:
        monkeypatch.setattr(rt, "_ensure_generation_locked", orig_ensure)
        rt.stop()

    # 2. Mid-batch stop must await already-submitted items before returning outcomes.
    rt2 = WorkflowRuntime(max_workers=2, max_node_workers=4)
    rt2.start(max_workers=2)
    started = threading.Event()
    finished = threading.Event()

    def worker(item: str) -> str:
        if item == "first":
            started.set()
            time.sleep(0.08)
            finished.set()
        return f"done:{item}"

    gen2 = rt2._generation
    assert gen2 is not None
    orig_submit = gen2.submit
    calls = 0

    def racing_submit(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            assert started.wait(2.0)
            rt2.stop(timeout=0.01)
        return orig_submit(*args, **kwargs)

    monkeypatch.setattr(gen2, "submit", racing_submit)
    try:
        outcomes = rt2.run_node_batch(worker, ["first", "second"])
        assert finished.is_set(), "run_node_batch returned while already-submitted node was still running"
        assert outcomes[0] == ("first", "done:first", None)
        assert outcomes[1][0] == "second" and outcomes[1][1] is None and isinstance(outcomes[1][2], RuntimeError)
    finally:
        rt2.stop(timeout=2.0)


def test_live_task_agent_subprocess_workflow_executes_in_desktop_owner_via_bridge(tmp_path: Path) -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class BridgeWorkflowModel(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            called = any(message.get("role") == "tool" for message in body["messages"])
            delta: dict[str, Any] = {
                "role": "assistant",
                "content": "Desktop bridge workflow finished." if called else "Starting bridged workflow.",
            }
            if not called:
                tool = next(
                    item["function"]["name"]
                    for item in body["tools"]
                    if item["function"]["name"].startswith("workflow_")
                )
                delta["tool_calls"] = [
                    {
                        "index": 0,
                        "id": "bridge-wf-call",
                        "type": "function",
                        "function": {"name": tool, "arguments": json.dumps({"text": "Bridge report"})},
                    }
                ]
            chunks = [
                {
                    "id": "mock",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": body["model"],
                    "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
                },
                {
                    "id": "mock",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": body["model"],
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop" if called else "tool_calls"}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
                },
            ]
            encoded = ("".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks) + "data: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: Any) -> None:
            return None

    model_server = ThreadingHTTPServer(("127.0.0.1", 0), BridgeWorkflowModel)
    model_thread = threading.Thread(target=model_server.serve_forever, daemon=True)
    model_thread.start()

    script = f'''
import json
import os
import sys
import time
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, str(Path(sys.argv[1]) / "tests"))
os.environ["VECTORVEIN_OUTPUT_DIR"] = str(Path.cwd() / "exports")

from cli import initialize
from fastapi_server import FastAPIServer
from models import Setting, WorkflowRunRecord, database
from utilities.config import cache, config
from utilities.workflow_recovery import OWNERS, process_owner
from api.workflow_api import WorkflowAPI, WorkflowRunRecordAPI
from workflow_runtime import workflow_runtime
from task_agent.service import TaskAgentService
from task_agent.workflow_bridge import bridge_mode
from task_agent_workflow_fixture import create_workflow

initialize()
setting = Setting.select().first()
setting.data["llm_settings"] = {{
    "VERSION": "2",
    "endpoints": [{{"id": "test", "api_key": "synthetic-key", "api_base": "http://127.0.0.1:{model_server.server_port}/v1"}}],
    "backends": {{
        "local": {{
            "models": {{
                "mock": {{
                    "id": "mock",
                    "enabled": True,
                    "endpoints": ["test"],
                    "function_call_available": True,
                    "context_length": 32768,
                    "max_output_tokens": 2048,
                }}
            }}
        }}
    }},
}}
setting.data["llm_settings"]["backends"]["deepseek"] = deepcopy(setting.data["llm_settings"]["backends"]["local"])
setting.save()

workflow = create_workflow()
api_server = FastAPIServer(host="127.0.0.1", port=0)
api_server.start()
assert bridge_mode() == "OWNER"
workflow_runtime.start(max_workers=2)
service = TaskAgentService(Path.cwd())
service.save_profile({{
    "permission_mode": "ask",
    "agent_id": "wf",
    "name": "Bridged workflow check",
    "instructions": "Call the workflow.",
    "workflow_ids": [workflow.wid.hex],
    "max_cycles": 5,
}})

def wait(tid, target):
    detail = None
    for _ in range(150):
        detail = service.get_task(tid)
        if detail["task"]["status"] == target:
            return detail
        if detail["task"]["status"] == "FAILED":
            raise AssertionError(detail)
        time.sleep(0.2)
    raise AssertionError(detail)

try:
    service.create_task({{
        "input_id": "bridged",
        "turn_input_id": "start",
        "goal": "Run the bridged workflow",
        "agent_id": "wf",
        "model_provider": "local",
        "model": "mock",
    }})
    detail = wait("bridged", "WAITING_FOR_APPROVAL")
    pending = detail["state"]["pendingInteraction"]
    service.approve({{
        "task_id": "bridged",
        "turn_id": detail["task"]["current_turn_id"],
        "request_id": pending["requestId"],
        "decision": "allow",
    }})
    detail = wait("bridged", "WAITING_FOR_WORKFLOW")
    run_id = detail["workflow_runs"][0]["run_id"]
    record = WorkflowRunRecord.get_by_id(run_id)
    assert record.status == "PAUSED", record.status
    # Proof that execution ran in the Desktop owner process via the authenticated loopback bridge:
    assert record.data.get(OWNERS) == [process_owner()], record.data.get(OWNERS)
    assert "0" in (record.data.get("_admitted_generations") or {{}})
    assert not record.data.get("_bridge_pending")

    # Deleting a paused run or purging a workflow with a paused run is rejected with 409.
    assert WorkflowRunRecordAPI().delete({{"rid": run_id}})["status"] == 409
    assert WorkflowAPI().trash_purge({{"wid": workflow.wid.hex}})["status"] == 409

    # Restart child App Server while paused, then submit HumanFeedback from Desktop.
    service.stop()
    service = TaskAgentService(Path.cwd())
    detail = wait("bridged", "WAITING_FOR_WORKFLOW")
    fb = detail["workflow_runs"][0]["feedback"][0]
    service.workflow_feedback({{
        "task_id": "bridged",
        "run_id": fb["run_id"],
        "generation": fb["generation"],
        "action_id": "fb-1",
        "answers": [{{"node_id": "review", "content": "Approved via desktop bridge"}}],
    }})
    detail = wait("bridged", "COMPLETED")
    assert detail["workflow_runs"][0]["status"] == "FINISHED"
    copies = list(service._task_workspace("bridged").rglob("*.md"))
    assert len(copies) == 1 and copies[0].read_text(encoding="utf-8") == "Approved via desktop bridge"
    print("live desktop bridge ok")
finally:
    service.stop()
    api_server.stop()
    workflow_runtime.stop(timeout=5.0)
    cache.close()
    database.close()
    config.close()
'''
    try:
        assert "live desktop bridge ok" in _run_isolated(script, tmp_path, timeout=180)
    finally:
        model_server.shutdown()
        model_server.server_close()
        model_thread.join(timeout=3)


def test_codex_r3_runtime_generation_fence_config_surrogates_and_log_tail(tmp_path: Path) -> None:
    from workflow_runtime import WorkflowRuntime
    from utilities.general.print_utils import LogServer

    # H1: Generation 1 with a delayed task cannot overlap Generation 2 during stop/start race.
    rt = WorkflowRuntime(max_workers=1)
    rt.start(max_workers=1)
    ran_threads: list[str] = []

    @rt.task(name="test.delayed_gen1")
    def delayed_gen1():
        ran_threads.append(threading.current_thread().name)
        return "g1"

    @rt.task(name="test.gen2_job")
    def gen2_job():
        ran_threads.append(threading.current_thread().name)
        return "g2"

    h1 = delayed_gen1.apply_async(countdown=0.05)
    assert rt.stop(timeout=2.0) is True
    with pytest.raises(RuntimeError, match="stopped|cancelled"):
        h1.get(timeout=2.0)
    rt.start(max_workers=1)
    try:
        assert gen2_job.delay().get(timeout=5.0) == "g2"
        time.sleep(0.08)
        assert all("g1" not in name for name in ran_threads), ran_threads
    finally:
        rt.stop(timeout=2.0)

    # M12: Config rejects unpaired Unicode surrogates and NaN BEFORE mutating live state and on initial load.
    cfg = _fresh_config(tmp_path / "cfg_strict")
    cfg.save("theme", "dark")
    cfg.close()
    with pytest.raises(UnicodeEncodeError):
        cfg.save("bad_surrogate", "\ud800")
    assert cfg.get("bad_surrogate") is None
    with pytest.raises(ValueError):
        cfg.save("bad_nan", float("nan"))
    assert cfg.get("bad_nan") is None
    assert json.loads(cfg.config_path.read_text(encoding="utf-8"))["theme"] == "dark"

    nan_dir = tmp_path / "cfg_nan_load"
    nan_dir.mkdir()
    (nan_dir / "config.json").write_text('{"data_path": "./data", "bad": NaN}', encoding="utf-8")
    with pytest.raises(ValueError):
        _fresh_config(nan_dir)
    surr_dir = tmp_path / "cfg_surr_load"
    surr_dir.mkdir()
    (surr_dir / "config.json").write_text('{"data_path": "./data", "bad": "\\ud800"}', encoding="utf-8")
    with pytest.raises(UnicodeEncodeError):
        _fresh_config(surr_dir)

    # H1a/H1b/H1c/M1: Reentrant stop() in cancel callback never deadlocks, slow cancel respects timeout budget,
    # concurrent stop/start cannot bypass callback fencing, and timed-out stop auto-reconciles to STOPPED.
    rt_reentrant = WorkflowRuntime(max_workers=1)
    rt_reentrant.start(max_workers=1)
    blk_entered = threading.Event()
    blk_release = threading.Event()
    cb_entered = threading.Event()
    cb_release = threading.Event()
    cb_done = threading.Event()

    @rt_reentrant.task(name="test.blk")
    def blk():
        blk_entered.set()
        blk_release.wait(5.0)
        return "blk"

    @rt_reentrant.task(name="test.queued_cb")
    def queued_cb():
        return "never"

    blk_h = blk.delay()
    assert blk_entered.wait(5.0)
    q_h = queued_cb.delay()

    def reentrant_slow_callback(_fut):
        cb_entered.set()
        # Re-entrantly invoking stop() from inside cancellation callback must never deadlock.
        assert rt_reentrant.stop(timeout=0.01) is False
        cb_release.wait(5.0)
        cb_done.set()

    q_h.add_done_callback(reentrant_slow_callback)
    t0 = time.monotonic()
    assert rt_reentrant.stop(timeout=0.02) is False
    elapsed = time.monotonic() - t0
    assert elapsed < 0.25, f"stop(timeout=0.02) exceeded budget: {elapsed:.3f}s"
    assert cb_entered.wait(2.0)
    # Concurrent stop/start while cancellation callback is still running must stay DRAINING.
    assert rt_reentrant.stop(timeout=0.01) is False
    with pytest.raises(RuntimeError, match="draining"):
        rt_reentrant.start(max_workers=1)
    # Releasing both worker and callback allows automatic reconciliation to STOPPED without another stop().
    blk_release.set()
    blk_h.get(timeout=5.0)
    cb_release.set()
    assert cb_done.wait(2.0)
    deadline = time.monotonic() + 2.0
    while rt_reentrant.state != "STOPPED" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert rt_reentrant.state == "STOPPED"
    rt_reentrant.start(max_workers=1)
    # Explicit future.cancel() while running must invoke on_cancel immediately without waiting for stop().
    gate_in = threading.Event()
    gate_out = threading.Event()
    canceled_live = threading.Event()
    f_gate = rt_reentrant.submit_callable(lambda: (gate_in.set(), gate_out.wait(5.0)))
    assert gate_in.wait(5.0)
    f_live_cancel = rt_reentrant.submit_callable(lambda: "never", on_cancel=canceled_live.set)
    assert f_live_cancel.cancel() is True
    assert canceled_live.wait(1.0)
    # Prove stop returns while the external callback is still blocked, independent of runner speed.
    cb_entered.clear()
    cb_release.clear()
    cb_done.clear()
    f_ext = rt_reentrant.submit_callable(lambda: "never")
    f_ext.add_done_callback(reentrant_slow_callback)
    try:
        assert rt_reentrant.stop(timeout=0.02) is False
        assert cb_entered.wait(2.0)
        assert f_ext.cancelled()
        assert not cb_done.is_set()
        assert rt_reentrant.state == "DRAINING"
    finally:
        cb_release.set()
        gate_out.set()
    f_gate.result(timeout=5.0)
    assert cb_done.wait(2.0)
    assert rt_reentrant.stop(timeout=2.0) is True

    # L2: LogServer.get_log_content preserves multi-byte UTF-8 and line order across multi-4KB blocks.
    log_dir = tmp_path / "utf8_logs"
    log_dir.mkdir()
    lines = [f"第{i:03d}行-" + ("中" * 40) for i in range(150)]
    (log_dir / "vector-vein.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    server = LogServer(log_path=log_dir)
    try:
        tail = server.get_log_content(tail=25)
        assert tail == list(reversed(lines[-25:]))
        assert all("\ufffd" not in line for line in tail)
    finally:
        server.stop(timeout=2.0)


def test_codex_r3_diamond_conditional_skip_and_monotonic_timeline_and_deleted_run_guard(tmp_path: Path) -> None:
    from utilities.workflow import Workflow

    def _node(nid: str) -> dict[str, Any]:
        return {"id": nid, "type": "Text", "category": "tools", "data": {"task_name": "text_processing.concat", "template": {}}}

    # H7a: Diamond reconvergence keeps Join active when only B is skipped.
    diamond = Workflow({
        "wid": "w1",
        "rid": "r1",
        "nodes": [_node("C"), _node("A"), _node("B"), _node("J")],
        "edges": [
            {"source": "C", "sourceHandle": "h1", "target": "A", "targetHandle": "in"},
            {"source": "C", "sourceHandle": "h2", "target": "B", "targetHandle": "in"},
            {"source": "A", "sourceHandle": "out", "target": "J", "targetHandle": "in_a"},
            {"source": "B", "sourceHandle": "out", "target": "J", "targetHandle": "in_b"},
        ],
    })
    diamond.mark_branches_skipped("C", ["h2"])
    assert diamond.data["skipped_nodes"] == ["B"]

    # H7b: Node fed only by two inactive conditional handles IS skipped.
    multi_disabled = Workflow({
        "wid": "w2",
        "rid": "r2",
        "nodes": [_node("C"), _node("X"), _node("Active")],
        "edges": [
            {"source": "C", "sourceHandle": "h1", "target": "Active", "targetHandle": "in"},
            {"source": "C", "sourceHandle": "h2", "target": "X", "targetHandle": "in_a"},
            {"source": "C", "sourceHandle": "h3", "target": "X", "targetHandle": "in_b"},
        ],
    })
    multi_disabled.mark_branches_skipped("C", ["h2", "h3"])
    assert multi_disabled.data["skipped_nodes"] == ["X"]

    # H7c: Sequential conditionals disabling all edges into a shared join node skip the join node.
    chained = Workflow({
        "wid": "w3",
        "rid": "r3",
        "nodes": [_node("A"), _node("B"), _node("J")],
        "edges": [
            {"source": "A", "sourceHandle": "off", "target": "J", "targetHandle": "in_a"},
            {"source": "A", "sourceHandle": "on", "target": "B", "targetHandle": "in"},
            {"source": "B", "sourceHandle": "off", "target": "J", "targetHandle": "in_b"},
        ],
    })
    chained.mark_branches_skipped("A", ["off"])
    assert chained.data["skipped_nodes"] == []
    chained.mark_branches_skipped("B", ["off"])
    assert chained.data["skipped_nodes"] == ["J"]

    # Isolated DB tests for H2 (deleted run rejected), H3 (definitive dispatch reject settled),
    # H4 (bridge provisional claim never returns already_admitted), H6 (failed feedback dispatch retryable),
    # H8 (stale cache cannot overwrite durable SUCCEEDED timeline), H9 (admission cache failure never leaks lease),
    # M8 (terminal child with active parent cannot be deleted).
    script = r'''
import sys
import uuid
from copy import deepcopy
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
from models import Workflow as Model, WorkflowRunRecord, create_tables, database
from utilities.config import cache, config
from utilities.workflow_stopping import guarded_execution, get_active_count, register_child
from utilities.workflow_timeline import read_timeline, reset_run, initialize_timeline
from utilities.workflow_feedback import resume_run
from api.utils import run_workflow_common
from api.workflow_api import WorkflowRunRecordAPI
from task_agent import workflow_bridge
from workflow_runtime import DispatchRejectedError, workflow_runtime

create_tables()

# H2: Deleted persistent UUID run must never execute queued work.
ran_deleted = []
@guarded_execution
def side_effect_fn(workflow_data):
    ran_deleted.append(workflow_data["rid"])
    return workflow_data

missing_rid = uuid.uuid4().hex
side_effect_fn({"rid": missing_rid, "nodes": [], "edges": []})
assert ran_deleted == [], ran_deleted

# H8: Stale cached RUNNING entry must never overwrite durable SUCCEEDED entry.
tl_data = {
    "rid": "tl-monotonic-test",
    "node_timeline": {
        "n1": {"node_id": "n1", "status": "SUCCEEDED", "started_at": 10, "finished_at": 20, "run_time": 0.01}
    },
}
cache.set("workflow:record:node_timeline:tl-monotonic-test", {
    "n1": {"node_id": "n1", "status": "RUNNING", "started_at": 10, "finished_at": None, "run_time": None}
})
merged_tl = read_timeline(tl_data)
assert merged_tl["n1"]["status"] == "SUCCEEDED", merged_tl

# H9: Cache write failure during admission must not leak durable _active_count.
model = Model.create(title="r3 checks", data={"nodes": [], "edges": []})
lease_rec = WorkflowRunRecord.create(workflow=model, data={"nodes": [], "edges": []}, status="RUNNING")
lease_data = {"rid": lease_rec.rid.hex, "wid": model.wid.hex, "nodes": [], "edges": []}
lease_rec.data = lease_data
lease_rec.save()

@guarded_execution
def ok_task(workflow_data):
    return workflow_data

orig_cache_set = cache.set
def fail_active_set(key, *args, **kwargs):
    if ":stop:active" in str(key):
        raise OSError("injected cache write failure")
    return orig_cache_set(key, *args, **kwargs)

with patch.object(cache, "set", side_effect=fail_active_set):
    ok_task(lease_data)
assert get_active_count(WorkflowRunRecord.get_by_id(lease_rec.rid), lease_rec.rid.hex) == 0

# H3: Definitive DispatchRejectedError settles run as FAILED instead of leaving RUNNING.
workflow_runtime.stop(timeout=2.0)
try:
    run_workflow_common({"nodes": [], "edges": []}, model)
except DispatchRejectedError:
    pass
else:
    raise AssertionError("Stopped runtime must raise DispatchRejectedError")
failed_rec = WorkflowRunRecord.select().order_by(WorkflowRunRecord.start_time.desc()).first()
assert failed_rec.status == "FAILED", failed_rec.status

# H4: Bridge provisional claim left behind on failed rollback must NOT return already_admitted.
workflow_runtime.start(max_workers=1)
workflow_bridge.start_workflow_bridge("http://127.0.0.1:8787")
prov_data = {
    "nodes": [],
    "edges": [],
    "_task_agent_submission": "sub-prov",
    "feedback_generation": 0,
    "_admitted_generations": {"0": {"task_id": "prov-1", "state": "pending"}},
}
prov_rec = WorkflowRunRecord.create(workflow=model, data=prov_data, status="RUNNING")
try:
    workflow_bridge._dispatch_owner_run(prov_rec.rid.hex, 0, "sub-prov")
except workflow_bridge.WorkflowBridgeError as exc:
    assert exc.code == "admission_uncertain" and exc.uncertain is True
else:
    raise AssertionError("Provisional claim must not return already_admitted")
workflow_bridge.stop_workflow_bridge()

# H6: Failed feedback dispatch with submission_id is retryable, not falsely acknowledged 200 while PAUSED.
fb_data = {
    "nodes": [{"id": "fb1", "type": "HumanFeedback", "category": "controlFlows", "data": {"task_name": "control_flows.human_feedback", "template": {"human_input": {"value": ""}, "output": {"value": ""}}}}],
    "edges": [],
    "pending_feedback_nodes": ["fb1"],
    "pending_feedback_runs": [],
    "feedback_generation": 0,
    "_feedback_waiting": True,
}
fb_rec = WorkflowRunRecord.create(workflow=model, data=fb_data, status="PAUSED")
fb_data["rid"] = fb_rec.rid.hex
fb_rec.data = fb_data
fb_rec.save()
with patch("background_task.workflow_tasks.run_workflow.delay", side_effect=DispatchRejectedError("stopped")):
    status1, _, rec1 = resume_run(fb_rec.rid.hex, [{"node_id": "fb1", "content": "yes"}], expected_generation=0, submission_id="act-1")
    assert status1 == 500 and rec1.status == "PAUSED"
dispatched_retry = []
with patch("background_task.workflow_tasks.run_workflow.delay", side_effect=lambda payload: dispatched_retry.append(payload)):
    status2, _, rec2 = resume_run(fb_rec.rid.hex, [{"node_id": "fb1", "content": "yes"}], expected_generation=0, submission_id="act-1")
    assert status2 == 200 and rec2.status == "RUNNING" and len(dispatched_retry) == 1

# M8: Deleting a terminal child referenced by an active parent returns 409.
parent_r = WorkflowRunRecord.create(workflow=model, data={"nodes": [], "edges": []}, status="PAUSED")
child_r = WorkflowRunRecord.create(workflow=model, data={"nodes": [], "edges": []}, status="FINISHED")
with cache.transact():
    register_child(parent_r.rid.hex, child_r.rid.hex)
assert WorkflowRunRecordAPI().delete({"rid": child_r.rid.hex})["status"] == 409

workflow_runtime.stop(timeout=2.0)
cache.close()
database.close()
config.close()
print("codex r3 invariants ok")
'''
    assert "codex r3 invariants ok" in _run_isolated(script, tmp_path)


def test_first_workflow_import_and_bilili_never_flash_console_on_windows(tmp_path: Path) -> None:
    script = r'''
import os
import sys
sys.path.insert(0, sys.argv[1])

underlying_calls = []
orig_system = os.system

def _spy_system(cmd):
    underlying_calls.append(cmd)
    return 0

os.system = _spy_system
sys.stdout = None
import bootstrap  # installs windowless os.system("") guard on Windows

import background_task.workflow_tasks  # noqa: F401
assert "bilili" not in sys.modules, "bilili should be imported lazily only by bilibili_crawler"
assert "yt_dlp" not in sys.modules, "yt_dlp should be imported lazily only by video crawlers"
assert underlying_calls == [], f"Unexpected os.system calls on workflow_tasks import: {underlying_calls}"

if os.name == "nt":
    import bilili.utils.console.colorful  # noqa: F401
    assert underlying_calls == [], f"bilili import must not spawn cmd.exe in windowless mode: {underlying_calls}"

sys.stdout = sys.__stdout__
print("no console flash ok")
'''
    assert "no console flash ok" in _run_isolated(script, tmp_path)
