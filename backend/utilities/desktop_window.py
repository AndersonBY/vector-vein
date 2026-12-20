"""Desktop close policy and the Windows notification-area icon."""

from __future__ import annotations

import json
import logging
import sys
import threading

from utilities.config import config

logger = logging.getLogger(__name__)
CLOSE_ACTIONS = frozenset({"ask", "tray", "exit"})
PROMPT_DECISIONS = frozenset({"cancel", "tray", "exit"})
_controller = None


def get_controller():
    return _controller


def window_settings():
    action = config.get("window.close_action", "ask")
    controller = get_controller()
    return {
        "close_action": action if isinstance(action, str) and action in CLOSE_ACTIONS else "ask",
        "tray_available": bool(controller and controller.tray_available),
    }


def save_close_action(action):
    if not isinstance(action, str) or action not in CLOSE_ACTIONS:
        raise ValueError("Invalid window close action")
    config.save("window.close_action", action)


def _labels():
    if config.get("language", "zh-CN") == "en-US":
        return {
            "open": "Open VectorVein",
            "exit": "Exit",
        }
    return {
        "open": "打开 VectorVein",
        "exit": "退出",
    }


def request_web_close_prompt(window, tray_available):
    payload = json.dumps({"tray_available": bool(tray_available)})
    return bool(window.evaluate_js(
        f"Boolean(window.__vectorveinRequestClose && window.__vectorveinRequestClose({payload}))"
    ))


class WindowsTray:
    def __init__(self, window, restore, exit_app):
        self.window = window
        self.restore = restore
        self.exit_app = exit_app
        self.icon = None
        self.menu = None
        self.image = None
        self.available = False

    def start(self):
        self._create_icon()
        self.icon.Visible = True
        self.available = True

    def _create_icon(self):
        from bootstrap import APP_ROOT
        from System.Drawing import Icon
        from System.Windows.Forms import ContextMenuStrip, NotifyIcon

        labels = _labels()
        self.menu = ContextMenuStrip()
        self.menu.Items.Add(labels["open"]).Click += self._restore
        self.menu.Items.Add(labels["exit"]).Click += self._exit
        self.icon = NotifyIcon()
        image_path = APP_ROOT / "web" / "favicon.ico"
        if image_path.is_file():
            self.image = Icon(str(image_path))
        self.icon.Icon = self.image or self.window.native.Icon
        self.icon.Text = "VectorVein"
        self.icon.ContextMenuStrip = self.menu
        self.icon.DoubleClick += self._restore

    def _restore(self, *_):
        threading.Thread(target=self.restore, daemon=True, name="tray-restore").start()

    def _exit(self, *_):
        threading.Thread(target=self.exit_app, daemon=True, name="tray-exit").start()

    def stop(self):
        self.available = False
        if self.icon is not None:
            self.icon.Visible = False
            self.icon.Dispose()
            self.icon = None
        if self.menu is not None:
            self.menu.Dispose()
            self.menu = None
        if self.image is not None:
            self.image.Dispose()
            self.image = None


class DesktopWindowController:
    def __init__(self, window, *, request_prompt=request_web_close_prompt, tray_factory=None, async_dispatch=True):
        self.window = window
        self.request_prompt = request_prompt
        self.tray = None
        self.exiting = False
        self.prompting = False
        self.in_tray = False
        self._lock = threading.Lock()
        self._async_dispatch = async_dispatch
        self._tray_factory = tray_factory or (WindowsTray if sys.platform == "win32" else None)

    @property
    def tray_available(self):
        return bool(self.tray and self.tray.available)

    def start(self):
        global _controller
        _controller = self
        if self._tray_factory:
            try:
                self.tray = self._tray_factory(self.window, self.restore, self.exit_app)
                self.tray.start()
            except Exception:
                logger.warning("System tray initialization failed", exc_info=False)
                self.stop()

    def _minimize_to_tray_locked(self):
        if not self.tray_available or self.exiting:
            raise RuntimeError("System tray unavailable")
        self.window.hide()
        self.in_tray = True

    def minimize_to_tray(self):
        with self._lock:
            self._minimize_to_tray_locked()

    def restore(self):
        with self._lock:
            if self.exiting:
                return
            self.window.show()
            if str(getattr(self.window.native, "WindowState", "")) == "Minimized":
                self.window.restore()
            self.in_tray = False

    def exit_app(self):
        with self._lock:
            self.exiting = True
            self.prompting = False
        self.window.destroy()

    def _open_close_prompt(self, tray_available):
        try:
            handled = bool(self.request_prompt(self.window, tray_available))
        except Exception:
            logger.warning("In-app close prompt failed; exiting window", exc_info=False)
            handled = False
        if handled:
            return
        should_destroy = False
        with self._lock:
            self.prompting = False
            if not self.exiting:
                self.exiting = True
                should_destroy = True
        if should_destroy:
            self.window.destroy()

    def on_closing(self):
        with self._lock:
            if self.exiting:
                return True
            if self.prompting:
                return False
            action = window_settings()["close_action"]
            if action == "exit":
                self.exiting = True
                return True
            if action == "tray" and self.tray_available:
                try:
                    self._minimize_to_tray_locked()
                    return False
                except Exception:
                    logger.warning("Could not minimize to system tray", exc_info=False)
            self.prompting = True
            tray_available = self.tray_available
        # Dispatch outside the WinForms closing callback because evaluate_js blocks waiting on the UI thread.
        if self._async_dispatch:
            threading.Thread(
                target=self._open_close_prompt,
                args=(tray_available,),
                daemon=True,
                name="close-prompt",
            ).start()
        else:
            self._open_close_prompt(tray_available)
        return False

    def resolve_close_prompt(self, action, remember=False):
        if not isinstance(action, str) or action not in PROMPT_DECISIONS:
            raise ValueError("Invalid close prompt decision")
        if not isinstance(remember, bool):
            raise ValueError("Invalid remember flag")
        should_destroy = False
        with self._lock:
            if self.exiting:
                self.prompting = False
                return {"action": "exit", **window_settings()}
            if action == "cancel":
                self.prompting = False
                return {"action": "cancel", **window_settings()}
            if action == "tray":
                try:
                    self._minimize_to_tray_locked()
                    if remember:
                        save_close_action("tray")
                except Exception:
                    if self.in_tray:
                        self.window.show()
                        self.in_tray = False
                    raise
                self.prompting = False
                return {"action": "tray", **window_settings()}
            if remember:
                save_close_action("exit")
            self.prompting = False
            self.exiting = True
            should_destroy = True
        if should_destroy:
            if self._async_dispatch:
                # Let the JS bridge return before WebView2 tears down.
                timer = threading.Timer(0.02, self.window.destroy)
                timer.daemon = True
                timer.start()
            else:
                self.window.destroy()
        return {"action": "exit", **window_settings()}

    def stop(self):
        global _controller
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            logger.warning("System tray cleanup failed", exc_info=False)
        finally:
            if _controller is self:
                _controller = None
