"""UI automation: the only module that sends input to the Claude Desktop window.

An action is a list of steps. With ``dry_run`` the steps are returned without
touching the app, so agents can inspect exactly what would be sent.

Step kinds:  ("focus",)  ("link", url)  ("keys", mac_combo)  ("paste", text)  ("wait", seconds)
             ("text_focus",)  stop unless a text field has keyboard focus (where the OS can tell)
"""

from __future__ import annotations

import os
import time

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.core.shortcuts import combo_for
from cli_anything.claude_desktop.plat import get_backend
from cli_anything.claude_desktop.plat.base import ENV_SKIP_FOCUS_CHECK, ENV_UI_DRY_RUN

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
        elif kind == "text_focus":
            described.append({"do": "check_text_focus"})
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
    focus_roles = []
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
        elif s["do"] == "check_text_focus":
            focus_roles.append(_require_text_focus(backend, action))
    result["executed"] = True
    result["checks"] = {"input_permission": permission.get("granted"), "claude_was_frontmost": frontmost}
    if focus_roles:  # the first check runs before the paste, the later ones before each Enter
        result["checks"]["focused_role_before_paste"] = focus_roles[0]
        result["checks"]["focused_roles"] = focus_roles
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


# Roles that mean "the page itself has focus, not a field in it": typed text would be lost.
NOT_A_TEXT_FIELD = {"AXWebArea", "AXScrollArea", "AXWindow", "AXApplication"}
# Claude Desktop's own interface is served from these hosts. A focused field on any other web page
# belongs to a page shown in the Browser pane.
APP_HOSTS = ("claude.ai", "claude.com")


def _is_app_page(url: str | None) -> bool:
    if not url:
        return False
    from urllib.parse import urlparse
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in APP_HOSTS)


def _foreign_page(ctx: dict) -> bool:
    """True when the focused control sits in a web page that is not Claude's own interface.

    Every page around the control must be Claude's own: a frame inside another page (about:srcdoc,
    about:blank) or a page whose address cannot be read does not count as Claude's.
    No page at all (the OS reported none) is unknown, not foreign.
    """
    urls = ctx.get("page_urls")
    if urls is None:
        urls = [ctx["page_url"]] if ctx.get("page_url") else []
    return bool(urls) and not all(_is_app_page(u) for u in urls)


def _require_text_focus(backend, action: str) -> str | None:
    """Stop before typing when keyboard focus is known to be somewhere other than Claude's own text fields:
    on a page (no field), or in a field of a web page shown in the Browser pane.

    None means the OS could not say; the caller still verifies delivery afterwards.
    """
    if os.environ.get(ENV_SKIP_FOCUS_CHECK, "") == "1":
        return None

    def bad(ctx):
        return ctx.get("role") in NOT_A_TEXT_FIELD or _foreign_page(ctx)
    ctx = backend.focused_context()
    if bad(ctx):
        time.sleep(0.5)  # the focus shortcut may still be landing
        ctx = backend.focused_context()
    if bad(ctx):
        role = ctx.get("role")
        where = (f"in a field of a web page in the Browser pane ({role})" if _foreign_page(ctx)
                 else f"on a page ({role})")
        raise CliError("composer_not_focused",
                       f"'{action}' stopped: keyboard focus is {where}, not on the message box. "
                       "Nothing further was typed and nothing was sent.",
                       hint="A page inside the Browser pane holds focus. Close the Browser pane "
                            "('browser pane' toggles it) or click the message box once, then retry.",
                       os_name=backend.name, details={"focused_role": role, "in_browser_page": _foreign_page(ctx)})
    return ctx.get("role")
