"""UI automation: the only module that sends input to the Claude Desktop window.

An action is a list of steps. With ``dry_run`` the steps are returned without
touching the app, so agents can inspect exactly what would be sent.

Step kinds:  ("focus",)  ("link", url)  ("keys", mac_combo)  ("paste", text)  ("wait", seconds)
             ("text_focus",)  stop unless a text field has keyboard focus (where the OS can tell)
             ("composer_empty",)     stop when the focused field already holds text
             ("verify_paste", text)  stop when the focused field clearly does not hold the pasted text
             ("read_focus",)         report the text of the focused field
             ("no_dialog",)          stop when the window shows a dialog that takes the keyboard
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
        elif kind == "composer_empty":
            described.append({"do": "check_composer_empty"})
        elif kind == "verify_paste":
            described.append({"do": "check_paste", "text": step[1]})
        elif kind == "read_focus":
            described.append({"do": "read_focused_field"})
        elif kind == "no_dialog":
            described.append({"do": "check_no_dialog"})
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
    if needs_input and getattr(backend, "failsafe_tripped", lambda: False)():
        # checked before the first key, so an abort cannot leave half a message in the message box
        raise CliError("ui_failsafe",
                       f"'{action}' did not start: the mouse pointer is in a screen corner, which is the input "
                       "library's abort signal. Nothing was typed and nothing was sent.",
                       hint="Move the pointer away from the screen corners and run the command again.",
                       os_name=backend.name, details={"typed": False, "sent": False, "steps_done": []})
    frontmost = None
    focus_roles = []
    done: list[str] = []
    pasted, paste_checks, composer = None, [], _UNREAD
    try:
        for s in described:
            if s["do"] in ("keys", "paste"):
                frontmost = _require_frontmost(backend, action)
            if s["do"] == "keys":
                backend.send_keys(s["combo"])
            elif s["do"] == "paste":
                backend.paste_text(s["text"])
                pasted = s["text"]
            elif s["do"] == "open_link":
                backend.open_url(s["url"])
            elif s["do"] == "focus_app":
                backend.focus_app()
            elif s["do"] == "wait":
                time.sleep(s["seconds"])
            elif s["do"] == "check_text_focus":
                focus_roles.append(_require_text_focus(backend, action))
            elif s["do"] == "check_composer_empty":
                _require_empty(backend, action)
            elif s["do"] == "check_paste":
                paste_checks.append(_require_paste(backend, action, s["text"]))
            elif s["do"] == "read_focused_field":
                composer = _focused_value(backend)
            elif s["do"] == "check_no_dialog":
                _require_no_dialog(backend, action)
            done.append(s["do"] if s["do"] != "keys" else f"keys {s['combo']}")
    except CliError as err:
        # say exactly how far the run got: a retry after a half-finished send types the text twice
        sent = pasted is not None and any(d.startswith("keys") and d.split()[-1].endswith("enter")
                                          for d in done[done.index("paste") + 1:]) if "paste" in done else False
        err.details = dict(err.details or {}, steps_done=done, typed=pasted is not None, sent=sent)
        if pasted is not None and not sent and err.code not in ("paste_not_applied",):
            err.message += (" The text had already been pasted into the message box and was not sent: it is "
                            "probably still there.")
            err.hint = ("Run 'chat clear-composer' before retrying, or the retry adds the text a second time. "
                        + (err.hint or "")).strip()
        raise
    result["executed"] = True
    result["checks"] = {"input_permission": permission.get("granted"), "claude_was_frontmost": frontmost}
    if focus_roles:  # the first check runs before the paste, the later ones before each Enter
        result["checks"]["focused_role_before_paste"] = focus_roles[0]
        result["checks"]["focused_roles"] = focus_roles
    if paste_checks:  # true = the field held the text, null = the OS could not say
        result["checks"]["paste_seen_in_field"] = paste_checks[-1]
    if composer is not _UNREAD:
        result["composer"] = composer
    result["verified"] = None
    result["note"] = ("Input was sent, but its effect is not confirmed by this command. "
                      "Confirm it with a read command (for example 'chat read' or 'sessions show').")
    return result


_UNREAD = object()


def _focused_value(backend) -> str | None:
    """Text of the focused field, or None when the OS does not give it."""
    value = backend.focused_context().get("value")
    return value if isinstance(value, str) else None


def _squash(text: str) -> str:
    return "".join(text.split())


BLOCKING_KINDS = ("workspace_trust", "model_safeguard", "dialog")


def _require_no_dialog(backend, action: str) -> None:
    """Stop before typing when the window shows a dialog that takes the keyboard (where it can be read)."""
    if os.environ.get(ENV_SKIP_FOCUS_CHECK, "") == "1":
        return
    from cli_anything.claude_desktop.core import dialogs

    def blocking():
        nodes = getattr(backend, "window_nodes", lambda: None)()
        return [d for d in dialogs.find_dialogs(nodes) if d["kind"] in BLOCKING_KINDS]
    found = blocking()
    if not found:
        time.sleep(0.7)  # a dialog that belongs to a screen just opened may still be appearing
        found = blocking()
    if found:
        d = found[0]
        raise CliError("blocked_by_dialog",
                       f"'{action}' stopped: the app is showing a dialog ({d['kind']}: {d['title'] or 'untitled'}), "
                       "so typed text would not reach the message box. Nothing was typed and nothing was sent.",
                       hint=(d.get("who_answers") or "Close or answer the dialog in the app.") +
                            " Then run the command again. 'window dialogs' shows it in full.",
                       os_name=backend.name, details={"dialogs": found})


def _require_empty(backend, action: str) -> None:
    """Stop before pasting into a message box that already holds text (a leftover from a failed send)."""
    if os.environ.get(ENV_SKIP_FOCUS_CHECK, "") == "1":
        return
    value = _focused_value(backend)
    if value is not None and value.strip():
        raise CliError("composer_not_empty",
                       f"'{action}' stopped: the message box already holds text, so pasting would add to it. "
                       "Nothing was typed and nothing was sent.",
                       hint="Read it with 'chat composer', empty it with 'chat clear-composer', then retry. "
                            "Pass --append to add to the existing text on purpose.",
                       os_name=backend.name, details={"composer": value[:2000], "composer_chars": len(value)})


def _require_paste(backend, action: str, text: str) -> bool | None:
    """After a paste: True when the field holds the text, None when that cannot be told.

    Stops whenever the field can be read and does not contain the text (whitespace aside).
    """
    if os.environ.get(ENV_SKIP_FOCUS_CHECK, "") == "1":
        return None
    want = _squash(text)
    value = _focused_value(backend)
    if value is not None and want not in _squash(value):
        time.sleep(0.4)  # the paste may still be landing
        value = _focused_value(backend)
    if value is None:
        return None
    got = _squash(value)
    if want in got:
        return True
    # A field that can be read and does not hold the text is a miss, whatever its length: live checks
    # showed mentions and slash commands keep their typed text in the field.
    raise CliError("paste_not_applied",
                   f"'{action}' stopped before sending: the message box does not hold the pasted text "
                   f"(it holds {len(value)} character(s)). Enter was not pressed.",
                   hint="The paste key may have arrived as a plain letter, or focus moved. Run 'chat clear-composer', "
                        "then retry.",
                   os_name=backend.name, details={"composer": value[:2000], "expected_chars": len(text)})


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
