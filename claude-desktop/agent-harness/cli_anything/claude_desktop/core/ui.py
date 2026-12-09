"""UI automation: the only module that sends input to the Claude Desktop window.

An action is a list of steps. With ``dry_run`` the steps are returned without
touching the app, so agents can inspect exactly what would be sent.

Step kinds:  ("focus",)  ("link", url)  ("keys", mac_combo)  ("paste", text)  ("wait", seconds)
"""

from __future__ import annotations

import os
import time

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.core.shortcuts import combo_for
from cli_anything.claude_desktop.plat import get_backend
from cli_anything.claude_desktop.plat.base import ENV_UI_DRY_RUN

Step = tuple


def session_link(session_id: str) -> str:
    return f"claude://claude.ai/epitaxy/{session_id}"


def open_session_steps(session_id: str | None) -> list[Step]:
    """Bring the app forward on a given session (or just focus it)."""
    if session_id:
        return [("link", session_link(session_id)), ("wait", 1.2)]
    return [("focus",), ("wait", 0.6)]


def shortcut(name: str) -> Step:
    return ("keys", combo_for(name))


def perform(action: str, steps: list[Step], *, dry_run: bool = False) -> dict:
    """Run (or describe) a UI action. Returns the same shape on every OS."""
    backend = get_backend()
    dry_run = dry_run or os.environ.get(ENV_UI_DRY_RUN, "") == "1"
    described = []
    for step in steps:
        kind = step[0]
        if kind == "keys":
            described.append({"do": "keys", "combo": backend.translate_combo(step[1])})
        elif kind == "paste":
            described.append({"do": "paste", "text": step[1]})
        elif kind == "link":
            described.append({"do": "open_link", "url": step[1]})
        elif kind == "wait":
            described.append({"do": "wait", "seconds": step[1]})
        elif kind == "focus":
            described.append({"do": "focus_app"})
        else:
            raise CliError("bad_step", f"Unknown UI step '{kind}'.")
    result = {"action": action, "method": "ui-automation", "os": backend.name,
              "executed": False, "dry_run": dry_run, "steps": described}
    if dry_run:
        return result
    backend.require_app()
    reason = backend.ui_unsupported_reason()
    needs_input = any(s["do"] in ("keys", "paste") for s in described)
    if reason and needs_input:
        raise CliError("ui_unsupported",
                       f"'{action}' needs UI automation, which is not supported on {backend.display_name}: {reason}",
                       hint=backend.ui_permission_note, os_name=backend.name)
    permission = backend.ui_permission_status() if needs_input else {"granted": None, "detail": "no input sent"}
    if needs_input and permission.get("granted") is False:
        raise CliError("ui_permission_missing",
                       f"'{action}' cannot send keys on {backend.display_name}: {permission.get('detail')}. Nothing was sent.",
                       hint=backend.ui_permission_note, os_name=backend.name)
    frontmost = None
    for s in described:
        if s["do"] in ("keys", "paste"):
            frontmost = _require_frontmost(backend, action)
        if s["do"] == "keys":
            backend.send_keys(s["combo"])
        elif s["do"] == "paste":
            backend.paste_text(s["text"])
        elif s["do"] == "open_link":
            backend.open_url(s["url"])
        elif s["do"] == "focus_app":
            backend.focus_app()
        elif s["do"] == "wait":
            time.sleep(s["seconds"])
    result["executed"] = True
    result["checks"] = {"input_permission": permission.get("granted"), "claude_was_frontmost": frontmost}
    result["verified"] = None
    result["note"] = ("Input was sent, but its effect is not confirmed by this command. "
                      "Confirm it with a read command (for example 'chat read' or 'sessions show').")
    return result


def _require_frontmost(backend, action: str) -> bool | None:
    """Refuse to send keys into another app. None means this OS cannot tell."""
    state = backend.frontmost_is_claude()
    if state is False:
        time.sleep(0.8)  # the app may still be coming forward
        state = backend.frontmost_is_claude()
    if state is False:
        raise CliError("app_not_frontmost",
                       f"'{action}' stopped: Claude Desktop is not the frontmost app, so keys would go elsewhere. "
                       "No further input was sent.",
                       hint="Bring Claude Desktop to the front (cli-anything-claude-desktop app focus) and retry.",
                       os_name=backend.name)
    return state
