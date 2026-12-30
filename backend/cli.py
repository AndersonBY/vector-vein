"""Headless workflow CLI sharing the desktop database and execution engine."""
from __future__ import annotations

import argparse
import io
import contextlib
import json
import os
import re
import sys
from copy import deepcopy
from pathlib import Path

from bootstrap import APP_ROOT


def read_json(file: Path):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def version():
    file = APP_ROOT / "version.txt"
    if file.exists():
        return file.read_text(encoding="utf-8").strip()
    match = re.search(r'^version\s*=\s*"([^"]+)"', (APP_ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else "unknown"


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--version", action="version", version=version())
    result.add_argument("--workspace", type=Path, default=APP_ROOT, help="Desktop installation or isolated workspace directory")
    result.add_argument("--settings", type=Path, help="External vv-llm settings for this process; never copied into the database")
    result.add_argument("--output-dir", type=Path, help="Artifact directory for this process")
    result.add_argument("--result-file", type=Path, help="Also save the command JSON result")
    groups = result.add_subparsers(dest="group", required=True)
    groups.add_parser("init", help="Initialize the workspace without opening a GUI")
    task_agent = groups.add_parser("task-agent").add_subparsers(dest="command", required=True)
    task_agent.add_parser("serve", help="Run the desktop Task Agent App Server over stdio")
    audit = task_agent.add_parser("audit", help="Verify the signed task ledger and export content-free audit records")
    audit.add_argument("task_id")
    control = task_agent.add_parser("control", help="Operate the VectorVein Task Agent control plane")
    control_commands = control.add_subparsers(dest="control_command", required=True)
    control_commands.add_parser("head", help="Return a compact control-plane HEAD snapshot")
    listing = control_commands.add_parser("list", help="List a control-plane catalog")
    listing.add_argument("--kind", choices=("skill", "mcp", "agent", "workflow", "task", "session"), required=True)
    listing.add_argument("--search", default="")
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--visibility", choices=("visible", "hidden", "all"), default="visible")
    detail = control_commands.add_parser("get", help="Read one control-plane object")
    detail.add_argument("--kind", choices=("skill", "mcp", "agent", "workflow", "task", "session"), required=True)
    detail.add_argument("id")
    detail.add_argument("--lod", type=int, choices=(0, 1, 2), default=1)
    action = control_commands.add_parser("act", help="Apply one validated control-plane intent")
    action.add_argument("operation", help="For example skill.save, mcp.test or workflow.update")
    action_input = action.add_mutually_exclusive_group(required=True)
    action_input.add_argument("--input-file", type=Path, help="JSON object containing the operation input")
    action_input.add_argument("--json", help="Inline JSON object containing the operation input")
    commands = groups.add_parser("workflow").add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--search", default="")
    listing.add_argument("--limit", type=int, default=20)
    get = commands.add_parser("get")
    get.add_argument("wid")
    create = commands.add_parser("create")
    create.add_argument("--file", type=Path, required=True)
    create.add_argument("--title")
    update = commands.add_parser("update")
    update.add_argument("wid")
    update.add_argument("--file", type=Path, required=True)
    update.add_argument("--title")
    update.add_argument("--expected-version", type=int, help="Refuse to overwrite a different saved version")
    patch = commands.add_parser("patch")
    patch.add_argument("wid")
    patch.add_argument("--inputs", type=Path, required=True, help="JSON array of node_id/field_name/value records")
    patch.add_argument("--expected-version", type=int)
    validate = commands.add_parser("validate")
    validate.add_argument("--file", type=Path, required=True)
    run = commands.add_parser("run")
    run.add_argument("wid")
    run.add_argument("--inputs", type=Path)
    run.add_argument("--full", action="store_true", help="Include all intermediate node values")
    status = commands.add_parser("status")
    status.add_argument("rid")
    status.add_argument("--full", action="store_true")
    records = commands.add_parser("records")
    records.add_argument("wid")
    records.add_argument("--limit", type=int, default=20)
    return result


def validate_data(data: dict):
    from utilities.workflow import Workflow
    from background_task.workflow_tasks import task_functions
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list) or not isinstance(data.get("edges"), list):
        raise ValueError("Workflow must contain nodes and edges arrays")
    nodes = {node["id"]: node for node in data["nodes"]}
    if len(nodes) != len(data["nodes"]):
        raise ValueError("Node IDs must be unique")
    for node in nodes.values():
        module, function = node["data"]["task_name"].split(".")
        if function not in task_functions.get(module, {}):
            raise ValueError(f"Unknown task: {module}.{function}")
    targets = set()
    for edge in data["edges"]:
        if edge.get("ignored"):
            continue
        for side in ("source", "target"):
            if edge[side] not in nodes or edge[side + "Handle"] not in nodes[edge[side]]["data"]["template"]:
                raise ValueError("Edge references an unknown node or field")
        target = (edge["target"], edge["targetHandle"])
        if target in targets:
            raise ValueError("A field may have only one incoming edge")
        targets.add(target)
    Workflow(deepcopy(data)).dag.topological_sort()


def apply_inputs(data, inputs):
    if not isinstance(inputs, list):
        raise ValueError("Inputs must be an array")
    nodes = {node["id"]: node for node in data["nodes"]}
    for item in inputs:
        node = nodes.get(item["node_id"])
        if node is None or item["field_name"] not in node["data"]["template"]:
            raise ValueError("Input references an unknown node or field")
        node["data"]["template"][item["field_name"]]["value"] = item["value"]


def initialize():
    from models import create_tables, database
    from utilities.config import config, Settings
    from peewee_migrate import Router
    from utilities.upgrade_backup import ensure_v1_upgrade_backup
    Path(config.data_path).mkdir(parents=True, exist_ok=True)
    ensure_v1_upgrade_backup(database)
    router = Router(database, migrate_dir=str(APP_ROOT / "migrations"))
    router.run()
    if os.name != "nt" and not database.is_closed() and not database.in_transaction():
        database.close()
        database.connect()
    create_tables()
    Settings()


def checked(response):
    if response.get("status") != 200:
        raise ValueError(response.get("msg", "Command failed"))
    return response["data"]


def record_result(record, full=False):
    from utilities.workflow_errors import workflow_error_payload
    result = {"rid": record.rid.hex, "wid": record.workflow.wid.hex, "status": record.status,
              "workflow_version": record.workflow_version, "outputs": {}}
    for node in record.data.get("nodes", []):
        fields = {name: item.get("value") for name, item in node["data"]["template"].items() if item.get("is_output")}
        if fields:
            result["outputs"][node["id"]] = fields
    if full:
        result["data"] = record.data
    if record.status == "FAILED":
        result.update(workflow_error_payload(record))
        result["error_task"] = record.data.get("error_task", "")
    return result


def execute(args):
    if args.group == "task-agent" and vars(args).get("command") == "control":
        from task_agent.control_plane import ControlPlane
        from task_agent.service import TaskAgentService
        from utilities.config import config
        from api.workflow_api import WorkflowAPI

        service = TaskAgentService(Path.cwd(), data_path=Path(config.data_path).resolve())
        try:
            plane = ControlPlane(service, WorkflowAPI())
            if args.control_command == "head":
                return plane.head(), 0
            if args.control_command == "list":
                return plane.list(args.kind, search=args.search, limit=args.limit, offset=args.offset, visibility=args.visibility), 0
            if args.control_command == "get":
                return plane.get(args.kind, args.id, lod=args.lod), 0
            if args.control_command == "act":
                if args.input_file is not None:
                    payload = read_json(args.input_file)
                else:
                    payload = json.loads(args.json)
                if not isinstance(payload, dict):
                    raise ValueError("Control-plane action input must be a JSON object")
                result, hints = plane.act(args.operation, payload)
                result["_hints"] = hints
                return result, 0
            raise ValueError("Unknown control-plane command")
        finally:
            service.stop()

    if args.group == "init":
        return {"workspace": str(Path.cwd()), "version": version()}, 0
    from api.workflow_api import WorkflowAPI
    from models import Workflow as WorkflowModel, WorkflowRunRecord
    from utilities.workflow import WorkflowData
    api = WorkflowAPI()
    if args.command == "list":
        data = checked(api.list({"search_text": args.search, "page_size": args.limit}))
        return {"total": data["total"], "workflows": [{k: row[k] for k in ("wid", "title", "version", "status")} for row in data["workflows"]]}, 0
    if args.command == "validate":
        spec = read_json(args.file)
        validate_data(spec.get("data", spec))
        return {"valid": True}, 0
    if args.command == "create":
        spec = read_json(args.file)
        data = spec.get("data", spec)
        validate_data(data)
        payload = {"title": args.title or spec.get("title") or args.file.stem, "brief": spec.get("brief", ""), "data": data}
        created = checked(api.create(payload))
        return {k: created[k] for k in ("wid", "title", "version")}, 0
    if args.command == "status":
        record = WorkflowRunRecord.get_or_none(WorkflowRunRecord.rid == args.rid)
        if record is None:
            raise ValueError("Run record not found")
        return record_result(record, args.full), 0
    if args.command == "records":
        query = WorkflowRunRecord.select().join(WorkflowModel).where(WorkflowModel.wid == args.wid).order_by(WorkflowRunRecord.start_time.desc()).limit(args.limit)
        return {"runs": [{"rid": record.rid.hex, "status": record.status, "workflow_version": record.workflow_version, "start_time": record.start_time.isoformat()} for record in query]}, 0
    saved = checked(api.get({"wid": args.wid}))
    if args.command == "get":
        return saved, 0
    if args.command in ("update", "patch"):
        if args.expected_version is not None and saved["version"] != args.expected_version:
            raise ValueError("Saved workflow version changed")
        payload = {key: saved[key] for key in ("title", "brief", "images", "language")}
        payload.update(wid=args.wid, tags=[tag["tid"] for tag in saved.get("tags", [])], refresh_tool_data=False)
        if args.command == "update":
            spec = read_json(args.file)
            data = spec.get("data", spec)
            payload["title"] = args.title or spec.get("title") or saved["title"]
            payload["brief"] = spec.get("brief", saved["brief"])
        else:
            data = deepcopy(saved["data"])
            apply_inputs(data, read_json(args.inputs))
        validate_data(data)
        payload["data"] = data
        updated = checked(api.update(payload))
        return {key: updated[key] for key in ("wid", "title", "version")}, 0
    data = deepcopy(saved["data"])
    if args.inputs:
        apply_inputs(data, read_json(args.inputs))
    validate_data(data)
    data["related_workflows"] = WorkflowData(data).related_workflows
    from utilities.workflow_timeline import reset_run, initialize_timeline
    reset_run(data)
    from utilities.workflow_recovery import claim_execution
    claim_execution(data)
    model = WorkflowModel.get_by_id(args.wid)
    record = WorkflowRunRecord.create(workflow=model, workflow_version=model.version, data=data, status="RUNNING", run_from=WorkflowRunRecord.RunFromTypes.CLI)
    data.update(wid=model.wid.hex, rid=record.rid.hex)
    record.data = data
    record.save()
    initialize_timeline(data)
    print(json.dumps({"event": "run_started", "rid": record.rid.hex}), file=sys.stderr, flush=True)
    from workflow_runtime import workflow_runtime
    from background_task.workflow_tasks import run_workflow
    with workflow_runtime.eager_mode(propagates=False):
        try:
            # Execute the workflow chain synchronously in-process.
            result = run_workflow.run(data)
            if not isinstance(result, dict):
                result.get(propagate=True)
        except (Exception, KeyboardInterrupt) as exc:
            record = WorkflowRunRecord.get_by_id(record.rid)
            if record.status not in ("FAILED", "STOPPING", "STOPPED", "PAUSED"):
                from utilities.workflow import Workflow
                from utilities.workflow_errors import add_failure, node_failure
                failed_data = {**record.data, "rid": record.rid.hex}
                add_failure(failed_data, node_failure(exc, failed_data, task_name="workflow.run"))
                Workflow(failed_data).report_workflow_status(500, "workflow.run")
    record = WorkflowRunRecord.get_by_id(record.rid)
    return record_result(record, args.full), 0 if record.status == "FINISHED" else 1


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    if isinstance(sys.stdin, io.TextIOWrapper):
        sys.stdin.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    for name in ("workspace", "settings", "output_dir", "result_file", "file", "inputs", "input_file"):
        value = getattr(args, name, None)
        if value is not None:
            setattr(args, name, value.resolve())
    args.workspace.mkdir(parents=True, exist_ok=True)
    if args.settings:
        os.environ["VECTORVEIN_LLM_SETTINGS_FILE"] = str(args.settings)
    if args.output_dir:
        os.environ["VECTORVEIN_OUTPUT_DIR"] = str(args.output_dir)
    os.chdir(args.workspace)
    code = 2
    try:
        if args.group == "task-agent" and args.command == "serve":
            from task_agent.workflow_bridge import consume_inherited_workflow_bridge
            consume_inherited_workflow_bridge()
            from task_agent.server import serve
            return serve()
        with contextlib.redirect_stdout(sys.stderr):
            if args.group == "task-agent" and args.command == "audit":
                from task_agent.session_storage import audit_session
                from task_agent.service import required_id
                from utilities.config import config
                result = audit_session(Path(config.data_path).resolve() / "task-agent", required_id(args.task_id, "task ID"))
                code = 0
            else:
                initialize()
                result, code = execute(args)
    except Exception as exc:
        from utilities.upgrade_backup import UpgradeBackupError
        from task_agent.control_plane import ControlPlaneError

        # Provider errors may contain credentials; only configuration errors expose a message.
        result = {"error": type(exc).__name__}
        if isinstance(exc, ControlPlaneError):
            result = {"error": "control_plane_error", "code": exc.code, "message": str(exc)}
            if exc.details:
                result["details"] = exc.details
        elif type(exc).__name__ == "ValidationError":
            result["message"] = "Configuration validation failed; check the selected settings and schema"
        elif isinstance(exc, (UpgradeBackupError, ValueError, FileNotFoundError)):
            result["message"] = str(exc)
    finally:
        if "workflow_runtime" in sys.modules:
            from workflow_runtime import workflow_runtime
            workflow_runtime.stop()
        if "utilities.config" in sys.modules:
            from utilities.config import cache, config
            from models import database
            cache.close()
            database.close()
            config.close()
    hints = result.pop("_hints", []) if isinstance(result, dict) else []
    encoded = json.dumps(result, ensure_ascii=False, default=str, indent=2)
    if args.result_file:
        args.result_file.parent.mkdir(parents=True, exist_ok=True)
        args.result_file.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    if hints:
        print("<hint>", file=sys.stderr)
        for hint in hints[:3]:
            print(str(hint), file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
