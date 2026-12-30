"""Run the desktop Task Agent App Server over stdio."""
from __future__ import annotations

import os
from contextlib import ExitStack
from pathlib import Path

from .workflow_bridge import consume_inherited_workflow_bridge

# Consume bridge credentials before importing runtime modules or starting any agent tools.
consume_inherited_workflow_bridge()

from vv_agent.app_server import AppServer, StdioJsonlTransport  # noqa: E402
from utilities.config import config  # noqa: E402
from .host import DesktopTaskAgentHost, runtime_factory_with_compaction_threshold  # noqa: E402
from .session_storage import open_session_store  # noqa: E402


def serve() -> int:
    from workflow_runtime import workflow_runtime

    consume_inherited_workflow_bridge()
    data_path = Path(config.data_path).resolve()
    task_root = data_path / "task-agent"
    task_root.mkdir(parents=True, exist_ok=True)
    os.environ["VV_AGENT_PRIVATE_ARTIFACT_ROOT"] = str(task_root / "retained")
    host = DesktopTaskAgentHost(task_root)

    with ExitStack() as stack:
        store = stack.enter_context(open_session_store(task_root, create=True))
        server = AppServer(transport=StdioJsonlTransport(), host=host, store=store, worker_level=3)
        server.kernel.runtime_factory = runtime_factory_with_compaction_threshold(server.kernel)
        stack.callback(server.kernel.close)
        if os.name == "nt":
            from .windows_commands import command_manager
            stack.callback(command_manager.shutdown)
        stack.callback(workflow_runtime.stop)
        stack.callback(host.shutdown)
        server.run_forever()
    return 0
