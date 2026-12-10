"""Code-mode keyboard shortcuts, written in macOS notation and translated per OS.

Source: the Claude Desktop documentation's shortcut table. On Windows and Linux,
Cmd -> Ctrl, Cmd+Option -> Alt, Cmd+Ctrl -> Ctrl+Alt; Ctrl shortcuts are unchanged.
"""

from __future__ import annotations

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat import get_backend

# name: (mac combo, description, area)
SHORTCUTS: dict[str, tuple[str, str, str]] = {
    "show-shortcuts": ("cmd+/", "Show keyboard shortcuts", "app"),
    "new-session": ("cmd+n", "New session", "sessions"),
    "close-session": ("cmd+w", "Close session", "sessions"),
    "next-session": ("cmd+shift+]", "Next session", "sessions"),
    "previous-session": ("cmd+shift+[", "Previous session", "sessions"),
    "switch-session-forward": ("ctrl+tab", "Switch between sessions (forward)", "sessions"),
    "switch-session-back": ("ctrl+shift+tab", "Switch between sessions (back)", "sessions"),
    "stop": ("esc", "Stop Claude's response", "chat"),
    "focus-prompt": ("cmd+shift+h", "Focus the message box", "chat"),
    "send": ("enter", "Send prompt / add diff comment", "chat"),
    "queue": ("cmd+enter", "Queue the typed message while Claude is working", "chat"),
    "select-all": ("cmd+a", "Select all text in the focused field", "chat"),
    "delete-selection": ("backspace", "Delete the selection in the focused field", "chat"),
    "accept-suggestion": ("tab", "Accept suggested prompt (empty prompt box)", "chat"),
    "toggle-diff": ("cmd+shift+d", "Toggle diff (Changes) pane", "changes"),
    "submit-comments": ("cmd+enter", "Submit all diff comments", "changes"),
    "toggle-browser": ("cmd+shift+b", "Toggle Browser pane", "browser"),
    "select-element": ("cmd+shift+s", "Select an element in the Browser", "browser"),
    "toggle-terminal": ("ctrl+`", "Toggle terminal pane", "terminal"),
    "close-pane": ("cmd+\\", "Close focused pane", "window"),
    "leave-split": ("cmd+ctrl+w", "Take focused session out of split view", "window"),
    "side-chat": ("cmd+;", "Open side chat", "side-chat"),
    "cycle-view-mode": ("ctrl+o", "Cycle transcript view modes (Normal, Thinking, Verbose)", "chat"),
    "permission-menu": ("cmd+shift+m", "Open permission mode menu", "chat"),
    "model-menu": ("cmd+shift+i", "Open model menu", "chat"),
    "effort-menu": ("cmd+shift+e", "Open effort menu (did not open in a live check on app 18.57950.1)", "chat"),
    "new-environment": ("cmd+option+0", "New-session screen: open the New environment dialog", "sessions"),
}
for _n in range(1, 10):
    SHORTCUTS[f"environment-{_n}"] = (f"cmd+option+{_n}", f"New-session screen: select environment {_n}", "sessions")
    SHORTCUTS[f"menu-item-{_n}"] = (str(_n), f"Select item {_n} in an open menu", "menus")


def table(os_name: str | None = None) -> list[dict]:
    backend = get_backend()
    rows = []
    changed = _overrides()
    for name, (mac, desc, area) in SHORTCUTS.items():
        combo = changed.get(name, mac)
        rows.append({"name": name, "area": area, "description": desc, "macos": combo,
                     "this_os": backend.translate_combo(combo), "os": backend.name,
                     "overridden": name in changed, "default": mac})
    return rows


def combo_for(name: str) -> str:
    """macOS-notation combo for a named shortcut."""
    if name not in SHORTCUTS:
        raise CliError("unknown_shortcut", f"Unknown shortcut '{name}'.",
                       hint="Run 'shortcuts list' for the names.")
    return _overrides().get(name, SHORTCUTS[name][0])


def _overrides() -> dict:
    from cli_anything.claude_desktop.core import overrides
    return overrides.load()["shortcuts"]
