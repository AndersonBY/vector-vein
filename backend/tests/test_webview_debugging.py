import pytest
import webview

from main import configure_webview_remote_debugging


def test_remote_debugging_is_disabled_without_explicit_port(monkeypatch):
    monkeypatch.delenv("VECTORVEIN_REMOTE_DEBUGGING_PORT", raising=False)
    webview.settings["REMOTE_DEBUGGING_PORT"] = None

    configure_webview_remote_debugging(False)

    assert webview.settings["REMOTE_DEBUGGING_PORT"] is None


def test_remote_debugging_requires_debug_mode(monkeypatch):
    monkeypatch.setenv("VECTORVEIN_REMOTE_DEBUGGING_PORT", "9222")

    with pytest.raises(RuntimeError, match="requires a debug build"):
        configure_webview_remote_debugging(False)


def test_remote_debugging_validates_and_sets_port(monkeypatch):
    monkeypatch.setenv("VECTORVEIN_REMOTE_DEBUGGING_PORT", "9222")
    webview.settings["REMOTE_DEBUGGING_PORT"] = None

    configure_webview_remote_debugging(True)

    assert webview.settings["REMOTE_DEBUGGING_PORT"] == 9222


@pytest.mark.parametrize("value", ["not-a-port", "80", "65536"])
def test_remote_debugging_rejects_invalid_port(monkeypatch, value):
    monkeypatch.setenv("VECTORVEIN_REMOTE_DEBUGGING_PORT", value)

    with pytest.raises((ValueError, RuntimeError)):
        configure_webview_remote_debugging(True)
