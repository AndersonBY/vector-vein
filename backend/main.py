# @Author: Bi Ying
# @Date:   2025-08-04
# Integrated FastAPI + PyWebView main application
from __future__ import annotations

import os
import sys
import threading
from html import escape
from pathlib import Path

import webview
from webview.dom import DOMEventHandler
from webview.window import Window

from bootstrap import APP_ROOT

from utilities.upgrade_backup import UpgradeBackupError

_upgrade_backup_error = None
try:
    from utilities.config import config, cache
    from models import create_tables, run_migrations
    from workflow_stream.server import WebSocketServer
    from fastapi_server import FastAPIServer
    from utilities.file_processing import static_file_server
    from utilities.general import LogServer, mprint
    from utilities.network import proxies_for_requests
except UpgradeBackupError as exc:
    if __name__ != "__main__":
        raise
    _upgrade_backup_error = exc


def configure_webview_remote_debugging(debug: bool) -> None:
    """Enable CDP only when an explicit debug port is requested."""
    raw_port = os.environ.get("VECTORVEIN_REMOTE_DEBUGGING_PORT")
    if raw_port is None or raw_port.strip() == "":
        return
    if not debug:
        raise RuntimeError(
            "VECTORVEIN_REMOTE_DEBUGGING_PORT requires a debug build or VECTORVEIN_DEBUG=1"
        )
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError("VECTORVEIN_REMOTE_DEBUGGING_PORT must be an integer") from exc
    if not 1024 <= port <= 65535:
        raise ValueError("VECTORVEIN_REMOTE_DEBUGGING_PORT must be between 1024 and 65535")
    webview.settings["REMOTE_DEBUGGING_PORT"] = port


class MainServer:
    def __init__(self):
        self._lifecycle_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._terminated_event = threading.Event()
        self._terminate_thread: threading.Thread | None = None
        self._terminating = False
        self._startup_thread: threading.Thread | None = None
        # Initialize debug and version info
        debug_flag_path = APP_ROOT / "DEBUG"
        version_path = APP_ROOT / "version.txt"

        if debug_flag_path.exists():
            self.DEBUG = debug_flag_path.read_text() == "1"
        else:
            self.DEBUG = os.environ.get("VECTORVEIN_DEBUG", "0") == "1"
        configure_webview_remote_debugging(self.DEBUG)
        if version_path.exists():
            VERSION = version_path.read_text().strip()
        else:
            VERSION = os.environ.get("VECTORVEIN_VERSION", "0.0.1")

        # Create data directories
        data_path = Path(config.data_path)
        if not data_path.exists():
            data_path.mkdir()
            (data_path / "static").mkdir()
            (data_path / "static" / "images").mkdir()

        # Initialize database
        run_migrations()
        create_tables()
        from utilities.workflow_recovery import recover_interrupted_runs
        recover_interrupted_runs()
        from workflow_runtime import cleanup_legacy_celery_artifacts
        removed_legacy = cleanup_legacy_celery_artifacts(data_path, APP_ROOT)
        if removed_legacy:
            mprint(f"Cleaned legacy Celery artifacts: {', '.join(path.name for path in removed_legacy)}")

        mprint(f"TIKTOKEN_CACHE_DIR: {os.environ['TIKTOKEN_CACHE_DIR']}")
        mprint(f"Debug: {self.DEBUG}")
        mprint(f"Version: {VERSION}")

        # Set up proxy configuration
        _proxies_for_requests = proxies_for_requests()
        mprint("Proxies", _proxies_for_requests)

        if "http" in _proxies_for_requests:
            os.environ["http_proxy"] = _proxies_for_requests["http"]
        if "https" in _proxies_for_requests:
            os.environ["https_proxy"] = _proxies_for_requests["https"]

        # Start fast core services required before creating the window.
        self.static_file_server = static_file_server
        self.static_file_server.start()

        self.workflow_runtime = None
        self.workflow_scheduler = None
        self.shortcuts_listener = None

        self.ws_server = WebSocketServer(host="localhost", start_port=8765)
        self.ws_server.start()
        cache.set("chat_ws_port", self.ws_server.port)

        self.log_server = LogServer()
        self.log_server.start()

        # Create API bridge for PyWebView
        from api_bridge import API

        api = API(self.DEBUG, VERSION)

        # Add all API classes like original main.py
        from api.workflow_api import (
            WorkflowAPI,
            WorkflowTagAPI,
            WorkflowTemplateAPI,
            WorkflowRunRecordAPI,
            WorkflowRunScheduleAPI,
        )
        from api.knowledge_base_api import KnowledgeBaseAPI
        from api.relational_database_api import (
            RelationalDatabaseAPI,
            RelationalDatabaseTableAPI,
            RelationalDatabaseTableRecordAPI,
        )
        from api.user_api import (
            LogAPI,
            SettingAPI,
            ShortcutAPI,
        )
        from api.remote_api import OfficialSiteAPI
        from api.task_agent_api import TaskAgentAPI

        api_class_list = [
            WorkflowAPI,
            WorkflowTagAPI,
            WorkflowTemplateAPI,
            WorkflowRunRecordAPI,
            WorkflowRunScheduleAPI,
            KnowledgeBaseAPI,
            RelationalDatabaseAPI,
            RelationalDatabaseTableAPI,
            RelationalDatabaseTableRecordAPI,
            SettingAPI,
            OfficialSiteAPI,
            ShortcutAPI,
            LogAPI,
            TaskAgentAPI,
        ]

        mprint("Registering API classes...")
        for api_class in api_class_list:
            api.add_apis(api_class)

        # Add additional API methods like original main.py
        # Ensure these methods are available to JS before the window is created.
        setattr(API, "get_drop_file_path", staticmethod(api.get_drop_file_path))

        # Expose native file/folder dialogs to JS early, using the active window when invoked.
        def _open_file_dialog(self, multiple=False):
            try:
                wnd = webview.windows[0] if webview.windows else None
            except Exception:
                wnd = None
            if wnd:
                result = wnd.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=multiple)
                if result:
                    return result if multiple else result[0]
            return [] if multiple else ""

        def _open_folder_dialog(self, initial_directory=""):
            try:
                wnd = webview.windows[0] if webview.windows else None
            except Exception:
                wnd = None
            if wnd:
                result = wnd.create_file_dialog(webview.FileDialog.FOLDER, directory=initial_directory)
                if result:
                    return result[0]
            return ""

        # # Register as instance methods (not static) so pywebview detects them
        setattr(API, "open_file_dialog", _open_file_dialog)
        setattr(API, "open_folder_dialog", _open_folder_dialog)

        # Debug: Print all registered methods
        if self.DEBUG:
            all_api_methods = [attr for attr in dir(API) if "__" in attr and not attr.startswith("_")]
            mprint(f"Total API methods registered (namespaced): {len(all_api_methods)}")
            mprint("First 10 namespaced methods:", all_api_methods[:10])
            # Verify open_file_dialog exposure on the api instance
            has_ofd = hasattr(api, "open_file_dialog")
            has_ofldr = hasattr(api, "open_folder_dialog")
            ofd_type = type(getattr(api, "open_file_dialog", None)).__name__
            ofldr_type = type(getattr(api, "open_folder_dialog", None)).__name__
            # List callable public methods on instance for sanity check
            public_callables = [name for name in dir(api) if not name.startswith("_") and callable(getattr(api, name))]
            mprint(f"open_file_dialog present: {has_ofd} ({ofd_type}), open_folder_dialog present: {has_ofldr} ({ofldr_type})")
            mprint(f"First 15 public callables on api instance: {public_callables[:15]}")

        mprint("API registration complete")

        # Store the api instance for later use
        self.api = api

        # Start FastAPI server using configured port or default
        api_host = config.get("api.host", "127.0.0.1")
        api_port = config.get("api.port", 8787)  # Default port 8787

        # Try to use configured port first
        try:
            self.api_server = FastAPIServer(host=api_host, port=api_port)
            self.api_server.start()
        except Exception as e:
            mprint(f"Failed to start on configured port {api_port}: {e}")
            # Fallback to auto-assign port
            mprint("Falling back to auto-assigned port...")
            self.api_server = FastAPIServer(host=api_host, port=0)
            self.api_server.start()
            # Save the auto-assigned port back to config for next time
            if self.api_server.actual_port:
                config.save("api.port", self.api_server.actual_port)

        # Save API server info to cache for external access
        cache.set("api_server_host", self.api_server.host)
        cache.set("api_server_port", self.api_server.actual_port)
        cache.set("api_server_url", f"http://{self.api_server.host}:{self.api_server.actual_port}")

        # Configure WebView URL - use FastAPI server to serve frontend
        if self.DEBUG:
            # In debug mode, check for Vite dev server first
            vite_url = os.environ.get("VITE_LOCAL")
            if vite_url and vite_url.startswith("http"):
                # Check if Vite dev server is actually running
                import httpx

                try:
                    response = httpx.get(vite_url, timeout=1)
                    if response.status_code == 200:
                        url = vite_url
                        mprint("Using Vite dev server for frontend")
                    else:
                        url = f"http://{self.api_server.host}:{self.api_server.actual_port}"
                        mprint("Vite dev server not responding, using FastAPI server for frontend")
                except Exception:
                    url = f"http://{self.api_server.host}:{self.api_server.actual_port}"
                    mprint("Vite dev server not available, using FastAPI server for frontend")
            else:
                url = f"http://{self.api_server.host}:{self.api_server.actual_port}"
                mprint("Using FastAPI server for frontend")
        else:
            url = f"http://{self.api_server.host}:{self.api_server.actual_port}"
            mprint("Using FastAPI server for frontend")

        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

        # Create WebView window with js_api support
        window = webview.create_window(
            f"VectorVein v{VERSION}",
            url=url,
            js_api=api,
            width=config.get("window.width", 1600),
            height=config.get("window.height", 1000),
            x=config.get("window.x", 0),
            y=config.get("window.y", 0),
            on_top=config.get("window.on_top", False),
            confirm_close=False,
        )
        assert window is not None
        self.window: Window | None = window
        from utilities.desktop_window import DesktopWindowController
        self.desktop_window = DesktopWindowController(window)
        window.events.before_show += self.desktop_window.start
        window.events.closing += self.desktop_window.on_closing
        window.events.closed += self.terminate

        # Start slower background daemons and warm up the Task Agent engine after window creation.
        self._startup_thread = threading.Thread(
            target=self._start_background_services,
            daemon=True,
            name="desktop-startup-services",
        )
        self._startup_thread.start()

    def _run_if_active(self, label: str, action, *, on_cancel=None) -> None:
        if self._stop_event.is_set():
            return
        try:
            action()
        except Exception as exc:
            mprint.warning(f"{label} failed: {exc}")
        finally:
            if self._stop_event.is_set() and on_cancel is not None:
                self._safe_shutdown_step(f"late {label}", on_cancel)

    def _start_background_services(self):
        def _start_task_agent():
            from task_agent.service import task_agent_service
            service = task_agent_service()
            service.scheduler.start()
            service.warm_up()

        def _stop_task_agent():
            from task_agent.service import stop_task_agent_service
            stop_task_agent_service()

        def _start_knowledge():
            from knowledge_base import knowledge_service
            knowledge_service().start()

        def _stop_knowledge():
            from knowledge_base import stop_knowledge_service
            stop_knowledge_service()

        def _start_shortcuts():
            from utilities.shortcuts import shortcuts_listener
            from api.user_api import register_shortcuts
            self.shortcuts_listener = shortcuts_listener
            register_shortcuts()

        def _stop_shortcuts():
            if self.shortcuts_listener is not None:
                self.shortcuts_listener.stop()

        def _start_workflow_runtime():
            from workflow_runtime import workflow_runtime
            workflow_runtime.start(max_workers=4)
            self.workflow_runtime = workflow_runtime

        def _stop_workflow_runtime():
            from workflow_runtime import workflow_runtime
            workflow_runtime.stop(timeout=2.0)

        def _start_workflow_scheduler():
            from utilities.workflow import workflow_scheduler
            self.workflow_scheduler = workflow_scheduler
            self.workflow_scheduler.start()

        def _stop_workflow_scheduler():
            if self.workflow_scheduler is not None:
                self.workflow_scheduler.stop()

        self._run_if_active("Task Agent background startup", _start_task_agent, on_cancel=_stop_task_agent)
        if not self._stop_event.is_set():
            try:
                _start_knowledge()
            except Exception:
                mprint.warning("Knowledge bases are unavailable (knowledge_unavailable). Retry from Knowledge bases.")
            finally:
                if self._stop_event.is_set():
                    self._safe_shutdown_step("late knowledge_service", _stop_knowledge)
        self._run_if_active("Global shortcut registration", _start_shortcuts, on_cancel=_stop_shortcuts)
        self._run_if_active("Workflow runtime startup", _start_workflow_runtime, on_cancel=_stop_workflow_runtime)
        self._run_if_active("Workflow scheduler startup", _start_workflow_scheduler, on_cancel=_stop_workflow_scheduler)

    @staticmethod
    def _safe_shutdown_step(label: str, action) -> None:
        try:
            action()
        except Exception as exc:
            mprint.warning(f"Shutdown step '{label}' failed: {type(exc).__name__}: {exc}")

    def terminate(self):
        """Terminate all services cleanly in reverse dependency order."""
        with self._lifecycle_lock:
            if self._terminating:
                already_terminating = True
                terminate_thread = self._terminate_thread
                startup_thread = None
            else:
                already_terminating = False
                self._terminating = True
                self._terminate_thread = threading.current_thread()
                terminate_thread = self._terminate_thread
                self._stop_event.set()
                startup_thread = self._startup_thread

        if already_terminating:
            if terminate_thread is not threading.current_thread():
                self._terminated_event.wait(timeout=30.0)
            return

        try:
            mprint("Terminating...")
            if startup_thread is not None and startup_thread.is_alive() and startup_thread is not threading.current_thread():
                startup_thread.join(timeout=5)

            if hasattr(self, "desktop_window"):
                self._safe_shutdown_step("desktop_window", self.desktop_window.stop)

            def _stop_task_agent():
                from task_agent.service import stop_task_agent_service
                stop_task_agent_service()

            self._safe_shutdown_step("task_agent", _stop_task_agent)

            if self.workflow_scheduler is not None:
                self._safe_shutdown_step("workflow_scheduler", self.workflow_scheduler.stop)

            # Revoke bridges and drain HTTP requests before stopping runtime and index owner.
            self._safe_shutdown_step("api_server", self.api_server.stop)

            def _stop_workflow_runtime():
                from workflow_runtime import workflow_runtime
                if not workflow_runtime.stop(timeout=5.0):
                    mprint.warning("Workflow runtime did not fully drain before timeout during shutdown")

            self._safe_shutdown_step("workflow_runtime", _stop_workflow_runtime)

            def _stop_knowledge():
                from knowledge_base import stop_knowledge_service
                stop_knowledge_service()

            self._safe_shutdown_step("knowledge_service", _stop_knowledge)
            self._safe_shutdown_step("static_file_server", self.static_file_server.shutdown)
            if self.shortcuts_listener is not None:
                self._safe_shutdown_step("shortcuts_listener", self.shortcuts_listener.stop)
            self._safe_shutdown_step("ws_server", self.ws_server.stop)
            mprint("Terminated.")
            self._safe_shutdown_step("log_server", self.log_server.stop)
            self._safe_shutdown_step("config", config.close)
            self._safe_shutdown_step("cache", cache.close)

            def _close_database():
                from models import database
                if not database.is_closed():
                    database.close()

            self._safe_shutdown_step("database", _close_database)
            self.window = None
        finally:
            self._terminated_event.set()

    @staticmethod
    def on_drop(e):
        """Handle file drop events"""
        files = e["dataTransfer"]["files"]
        if len(files) == 0:
            return e

        for file in files:
            cache.set(f"drop_file_{file.get('name')}", file.get("pywebviewFullPath"), expire=60)

        return e

    @staticmethod
    def on_moved(x, y):
        """Handle window move events"""
        config.save("window.x", x)
        config.save("window.y", y)

    @staticmethod
    def on_resized(width, height):
        """Handle window resize events"""
        config.save("window.width", width)
        config.save("window.height", height)

    def bind(self, window: Window):
        """Bind event handlers to window"""
        drop_event = getattr(window.dom.document.events, "drop")
        drop_event += DOMEventHandler(MainServer.on_drop)
        window.events.resized += MainServer.on_resized
        window.events.moved += MainServer.on_moved

    def start(self):
        """Start the application"""
        gui_backend = "qt" if sys.platform.startswith("linux") else None
        webview.start(self.bind, [self.window], gui=gui_backend, debug=self.DEBUG, http_server=False)


def main():
    try:
        if _upgrade_backup_error is not None:
            raise _upgrade_backup_error
        main_server = MainServer()
    except UpgradeBackupError as exc:
        message = (
            "升级前自动备份失败，旧数据未迁移。请检查磁盘空间、目录权限，"
            "并关闭旧版程序后重试。\n\n" + str(exc)
        )
        if sys.stderr is not None:
            print(message, file=sys.stderr)
        webview.create_window(
            "VectorVein 升级已中止",
            html='<html lang="zh-CN"><meta charset="utf-8">'
            '<body style="font-family:sans-serif;padding:24px">'
            "<h2>升级已中止</h2><p>" + escape(message).replace("\n", "<br>") + "</p></body></html>",
            width=600,
            height=320,
        )
        gui_backend = "qt" if sys.platform.startswith("linux") else None
        webview.start(gui=gui_backend, http_server=False)
        return 1
    try:
        main_server.start()
    finally:
        main_server.terminate()
    return 0


if __name__ == "__main__":
    exit_code = main()
    # On Windows, pythonnet's atexit CLR shutdown deadlocks after WinForms/WebView2 closes,
    # while skipping unload crashes CLR finalizers during Py_FinalizeEx. All app services,
    # logs, config, cache, and SQLite connections are already closed cleanly by terminate().
    if os.name == "nt" and "pythonnet" in sys.modules:
        import logging

        logging.shutdown()
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                try:
                    stream.flush()
                except OSError:
                    pass
        os._exit(exit_code)
    raise SystemExit(exit_code)
