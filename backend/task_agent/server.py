"""Run the desktop Task Agent App Server over stdio."""
from __future__ import annotations

import os
from contextlib import ExitStack
from pathlib import Path

from vv_agent.app_server import AppServer, StdioJsonlTransport
from utilities.config import config
from .host import DesktopTaskAgentHost
from .session_storage import open_session_store


def serve() -> int:
    data_path = Path(config.data_path).resolve()
    task_root = data_path / "task-agent"
    task_root.mkdir(parents=True, exist_ok=True)
    os.environ["VV_AGENT_PRIVATE_ARTIFACT_ROOT"] = str(task_root / "retained")
    host = DesktopTaskAgentHost(task_root)

    with ExitStack() as stack:
        store = stack.enter_context(open_session_store(task_root, create=True))
        server = AppServer(transport=StdioJsonlTransport(), host=host, store=store, worker_level=3)
        stack.callback(server.kernel.close)
        if os.name == "nt":
            from .windows_commands import command_manager
            stack.callback(command_manager.shutdown)
        stack.callback(host.shutdown)
        server.run_forever()
    return 0
