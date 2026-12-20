# Window close behavior and system tray

The Windows desktop application keeps a notification-area icon while running.
Double-clicking it, or choosing **Open VectorVein** in its menu, restores the window.
Restoring preserves a maximized window. The tray menu's **Exit** closes the application
directly, regardless of the saved window-close policy.

Closing the window defaults to an in-app confirmation modal (`DesktopCloseModal.vue`)
styled with VectorVein's theme tokens, offering **Minimize to tray**, **Exit** and
**Cancel**. **Do not ask again** remembers the selected action after it succeeds.
Cancel never changes the preference. Minimizing hides the window without closing it:
Agent execution, workflow services and both schedulers remain running.

**Settings → Window & tray** provides three policies: ask every time, minimize to tray,
and exit. Changes save immediately. This section also provides an explicit minimize
button. The policy is stored as `window.close_action` in `config.json`, alongside the
existing window size, position and pin settings. It does not enter model settings or
the business-settings form. Normal shutdown flushes pending configuration writes.

`utilities/desktop_window.py` owns the close policy controller and Windows tray resources.
The Windows tray adapter uses the WinForms `NotifyIcon` runtime already loaded by pywebview.
On `closing`, the controller cancels the immediate native close and dispatches
`window.__vectorveinRequestClose` asynchronously off the UI thread so WebView2 never
deadlocks; if the frontend bridge is not yet mounted, the controller falls back to closing
the window cleanly rather than leaving it unclosable. Tray startup or hide failure never
allows an invisible application without a restore entry.

The existing settings bridge exposes:

- `get_window_setting`: close policy and current tray availability.
- `update_window_setting` with `close_action`: validates and saves `ask`, `tray` or `exit`.
- `minimize_to_tray`: hides the active desktop window, or returns 503 if unavailable.
- `resolve_close_prompt`: applies the user's modal choice (`cancel`, `tray`, or `exit`)
  with an optional boolean `remember` flag.

`test_desktop_window.py` covers close-policy branches, remembering/resetting choices,
tray exit, unavailable native services, frontend prompt fallback, reentrant close
requests, validation, bridge responses, and headless Windows tray construction.
`desktopCloseModal.test.js` covers the Vue modal interactions and error recovery.
