"""Run the desktop Task Agent App Server over stdio."""
from __future__ import annotations

import logging
import os
import threading
from contextlib import ExitStack
from pathlib import Path

from .workflow_bridge import consume_inherited_workflow_bridge

# Consume bridge credentials before importing runtime modules or starting any agent tools.
consume_inherited_workflow_bridge()

from vv_agent.app_server import AppServer, StdioJsonlTransport  # noqa: E402
from utilities.config import config  # noqa: E402
from .host import DesktopTaskAgentHost  # noqa: E402
from .session_storage import open_session_store  # noqa: E402


logger = logging.getLogger(__name__)


def _warm_llm_client() -> None:
    try:
        from vv_agent.llm import vv_llm_client as _client  # noqa: F401
    except Exception as exc:
        logger.warning("Task Agent LLM client warmup skipped (%s)", type(exc).__name__)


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
        stack.callback(server.kernel.close)
        if os.name == "nt":
            from .windows_commands import command_manager
            stack.callback(command_manager.shutdown)
        stack.callback(workflow_runtime.stop)
        stack.callback(host.shutdown)
        threading.Thread(target=_warm_llm_client, daemon=True, name="task-agent-llm-warmup").start()
        server.run_forever()
    return 0
