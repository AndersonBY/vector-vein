"""Delete quiescent task history while preserving every workspace file."""
from __future__ import annotations

import json

from .projection import build_timeline, project_event


class DeletionConflict(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_tasks(store, tasks):
    from .workflows import TERMINAL, workflow_run_views
    for task in tasks:
        if task['status'] not in {'COMPLETED', 'FAILED', 'INTERRUPTED'}:
            raise DeletionConflict('active_task')
        if any(review.get('status') == 'reviewing' for review in store.risk_reviews(task['tid'])):
            raise DeletionConflict('engine_busy')
        jobs = store.workflow_jobs(task['tid'])
        if jobs and (any(job['result'] is None for job in jobs) or
                     any(run['status'] not in TERMINAL for run in workflow_run_views(store, task['tid']))):
            raise DeletionConflict('active_workflow')
        mcp_jobs = store.mcp_jobs(task['tid'])
        if mcp_jobs and any(
            job.get('result') is None
            or str(job.get('status') or '').upper() in {'ADMITTED', 'DISPATCHING', 'UNKNOWN'}
            or bool((job.get('payload') or {}).get('dispatch_uncertain'))
            for job in mcp_jobs
        ):
            raise DeletionConflict('active_mcp')
        timeline, _ = build_timeline(store.events(task['tid']))
        if any(item.get('command_status') in {'running', 'stopping', 'unknown'} for item in timeline):
            raise DeletionConflict('active_command')


def _purge_sessions(task_root, tasks):
    from vv_agent.session.content_runtime import durable_content_store
    from vv_agent.session.deletion import Principal, SessionDeletionStore
    from vv_agent.session.projection import hydration_for_session_store, project_records
    from .session_storage import LEDGER_NAME, open_session_store

    if not (task_root / LEDGER_NAME).is_file():
        if any(task["config_snapshot"].get("session_format") == "S1" and task["status"] != "PENDING" for task in tasks):
            raise DeletionConflict("unsupported_store")
        return
    with open_session_store(task_root) as sdk:
        tenant = sdk.tenant_id
        deletion = SessionDeletionStore(sdk, durable_content_store(sdk))
        roots = {}
        for task in tasks:
            root = task["thread_id"]
            rows = sdk.connection.execute("""
                WITH RECURSIVE owned(id) AS (
                    SELECT session_id FROM sk_session WHERE tenant_id=? AND session_id=?
                    UNION SELECT s.session_id FROM sk_session s JOIN owned ON s.parent_session_id=owned.id
                    WHERE s.tenant_id=?
                )
                SELECT s.session_id, s.deletion_state,
                    s.phase NOT IN ('idle','closed') OR coalesce(s.lease_until_ms,0)>session_now_ms()
                    OR EXISTS(SELECT 1 FROM sk_inbox i WHERE i.tenant_id=s.tenant_id
                        AND i.session_id=s.session_id AND consumed_seq IS NULL)
                FROM sk_session s JOIN owned ON s.session_id=owned.id WHERE s.tenant_id=?
            """, (tenant, root, tenant, tenant)).fetchall()
            if not rows and task["config_snapshot"].get("session_format") == "S1":
                # The SDK may have committed before the product transaction was interrupted.
                deletion.verify_tombstones(tenant, root)
                continue
            if rows and all(state == 'purging' for _, state, _ in rows):
                # Keys may already be gone. purge_session verifies the signed scope
                # and original actor before continuing an explicitly confirmed purge.
                pending = sdk.connection.execute(
                    "SELECT actor FROM sk_tombstone WHERE tenant_id=? AND session_id=? AND scope_root_session_id=?",
                    (tenant, root, root),
                ).fetchone()
                if pending is None:
                    raise DeletionConflict("unsupported_store")
                roots[root] = Principal.from_dict(json.loads(pending[0]))
                continue
            if any(busy for _, _, busy in rows):
                raise DeletionConflict('engine_busy')
            for sid, state, _ in rows:
                if state != 'live':
                    raise DeletionConflict('engine_busy')
                _, records, _ = sdk.read_state(sid)
                if sid == root:
                    roots[root] = Principal.from_dict(records[0].record.payload["principal"])
                events = project_records(records, hydration=hydration_for_session_store(sdk, sid))
                timeline, _ = build_timeline([item for event in events if (item := project_event(event.to_dict())) is not None])
                if any(item.get('command_status') in {'running', 'stopping', 'unknown'} for item in timeline):
                    raise DeletionConflict('active_command')
        for root, actor in roots.items():
            deletion.purge_session(tenant, root, actor=actor)


def delete_history(store, task_root, tasks, *, project=None, expected_task_count=None):
    with store.connect() as connection:
        connection.execute('BEGIN IMMEDIATE')
        if project is not None:
            current = connection.execute('SELECT * FROM task_projects WHERE project_id=?', (project['project_id'],)).fetchone()
            if current is None or current['updated_at'] != project['updated_at']:
                raise DeletionConflict('changed')
            current_tasks = connection.execute('SELECT tid,updated_at FROM tasks WHERE project_id=?', (project['project_id'],)).fetchall()
            if len(current_tasks) != expected_task_count:
                raise DeletionConflict('changed')
        else:
            current_tasks = connection.execute('SELECT tid,updated_at FROM tasks WHERE tid=?', (tasks[0]['tid'],)).fetchall()
        if {(row['tid'], row['updated_at']) for row in current_tasks} != {(task['tid'], task['updated_at']) for task in tasks}:
            raise DeletionConflict('changed')
        connection.execute('CREATE TEMP TABLE deleting_tasks(tid TEXT PRIMARY KEY,thread_id TEXT)')
        connection.executemany('INSERT INTO deleting_tasks VALUES(?,?)', [(task['tid'], task['thread_id']) for task in tasks])
        for table in ('task_projection', 'task_events', 'task_commands', 'task_workflow_jobs', 'task_mcp_jobs', 'task_model_failures', 'task_risk_reviews', 'task_completion_effects', 'messages'):
            connection.execute(f'DELETE FROM {table} WHERE task_id IN (SELECT tid FROM deleting_tasks)')
        connection.execute('DELETE FROM tasks WHERE tid IN (SELECT tid FROM deleting_tasks)')
        if project is not None:
            connection.execute("DELETE FROM task_schedules WHERE json_extract(data, '$.project_id')=?", (project['project_id'],))
            connection.execute('DELETE FROM task_projects WHERE project_id=?', (project['project_id'],))
        # Apply all reversible business changes before the SDK destroys any session key.
        from .session_storage import UnsupportedSessionStore
        try:
            _purge_sessions(task_root, tasks)
        except UnsupportedSessionStore as error:
            raise DeletionConflict("unsupported_store") from error
    return {'deleted': True, 'task_ids': [task['tid'] for task in tasks], 'project_id': project['project_id'] if project else None}
