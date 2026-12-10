"""cli-anything-claude-desktop: an agent-native CLI for Claude Desktop's Code mode.

Routes, in order of preference: local files (FILE), app state (APPDATA), logs (LOG),
git/gh (GIT), deep links (LINK), and only then UI automation (marked "[UI automation]").
Actions with no automatable route still exist and fail with a clear error.
"""

from __future__ import annotations

import functools
import json
import re
import shlex
import sys
import time
from pathlib import Path

import click

from cli_anything.claude_desktop import __version__
from cli_anything.claude_desktop.core import export as export_mod
from cli_anything.claude_desktop.core import dialogs, gitops, project, shortcuts, store, transcript, ui
from cli_anything.claude_desktop.core.errors import CliError, human_only, not_automatable
from cli_anything.claude_desktop.core.session import Session
from cli_anything.claude_desktop.plat import get_backend

UI_TAG = "[UI automation]"
NA_TAG = "[not automatable]"
HUMAN_TAG = "[human only]"
CONTEXT = {"help_option_names": ["-h", "--help"], "max_content_width": 100}
_state: dict = {"json": False, "session": None, "project": None, "dry_run": False, "repl": False}


# --------------------------------------------------------------------- output
def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _human(data, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(data, str):
        return data
    if isinstance(data, list):
        if not data:
            return pad + "(none)"
        if all(isinstance(x, dict) for x in data):
            keys = [k for k in data[0] if not isinstance(data[0][k], (dict, list))][:7]
            rows = [[_cell(x.get(k)) for k in keys] for x in data]
            widths = [min(48, max(len(k), *(len(r[i]) for r in rows))) for i, k in enumerate(keys)]
            lines = [pad + "  ".join(k.upper().ljust(w) for k, w in zip(keys, widths))]
            lines += [pad + "  ".join(c[:w].ljust(w) for c, w in zip(r, widths)) for r in rows]
            return "\n".join(lines)
        return "\n".join(pad + "- " + _cell(x) for x in data)
    if isinstance(data, dict):
        lines = []
        for k, v in data.items():
            if isinstance(v, (dict, list)) and v:
                lines.append(f"{pad}{k}:")
                lines.append(_human(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: {_cell(v)}")
        return "\n".join(lines)
    return pad + _cell(data)


def _cell(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v).replace("\n", " ")


def emit(command: str, data, human: str | None = None) -> None:
    if _state["json"]:
        click.echo(json.dumps({"ok": True, "command": command, "os": get_backend().name, "data": data},
                              indent=2, ensure_ascii=False))
    else:
        click.echo(human if human is not None else _human(data))


def fail(command: str, err: CliError) -> None:
    if not err.os_name:
        err.os_name = get_backend().name
    if _state["json"]:
        click.echo(json.dumps({"ok": False, "command": command, "os": err.os_name, "error": err.to_dict()},
                              indent=2, ensure_ascii=False))
    else:
        click.echo(f"Error [{err.code}] on {err.os_name}: {err.message}", err=True)
        if err.hint:
            click.echo(f"  Hint: {err.hint}", err=True)
    if _state["repl"]:
        raise click.exceptions.Exit(err.exit_code)
    sys.exit(err.exit_code)


def handle_error(command: str):
    """Decorator: turn CliError (and unexpected OS / value errors) into the standard error output."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except CliError as err:
                fail(command, err)
            except (click.exceptions.Exit, click.exceptions.Abort, click.ClickException):
                raise
            except Exception as exc:  # never let a traceback replace the JSON envelope
                fail(command, CliError("unexpected_error", f"{type(exc).__name__}: {exc}"))
        return wrapper
    return deco


def cmd(group: click.Group, name: str, *, tag: str = "", session: bool = False, help: str = "",
        numeric: bool = False):
    """Register a command: adds --json (and -s/--session), the route tag, and error handling."""
    full = f"{group.name} {name}"

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, as_json=False, session_ref=None, **kwargs):
            prev = dict(_state)
            if as_json:
                _state["json"] = True
            if session_ref:
                _state["session"] = session_ref
            try:
                handle_error(full)(_run_and_emit)(fn, full, args, kwargs)
            finally:
                _state.update(prev)

        doc = (help or fn.__doc__ or "").strip()
        wrapper = click.option("--json", "as_json", is_flag=True, help="Machine-readable JSON output.")(wrapper)
        if session:
            wrapper = click.option("-s", "--session", "session_ref", default=None,
                                   help="Session id, id prefix, unique title text, or 'latest'.")(wrapper)
        else:
            wrapper = click.option("--session", "session_ref", default=None, hidden=True)(wrapper)
        # numeric: the command takes an index that may be negative ("-1" = last), so "-1" must not be
        # parsed as an option.
        settings = dict(CONTEXT, ignore_unknown_options=True) if numeric else CONTEXT
        return group.command(name, help=f"{tag} {doc}".strip(), context_settings=settings)(wrapper)

    return deco


def _run_and_emit(fn, full, args, kwargs) -> None:
    data = fn(*args, **kwargs)
    if data is not None:
        human = None
        if isinstance(data, tuple):
            data, human = data
        emit(full, data, human)


# -------------------------------------------------------------------- helpers
def _rec() -> dict:
    ref = _state["session"] or Session().current
    if not ref and _state.get("project"):
        rows = store.list_sessions(project=str(_state["project"]), include_archived=True, limit=1)
        if not rows:
            raise CliError("no_session_in_project", f"No session runs in project '{_state['project']}'.",
                           hint="Run 'sessions projects' to see the folders that have sessions.")
        ref = rows[0]["id"]
    if not ref:
        raise CliError("no_session_selected", "No session was given.",
                       hint="Pass -s <id|title|latest>, or run 'sessions use <id>' once.")
    return store.find_record(ref)


def _conv(rec: dict | None = None) -> transcript.Conversation:
    rec = rec or _rec()
    return transcript.Conversation(transcript.read_records(store.session_transcripts(rec)))


def _cwd(rec: dict | None = None, sub: str | None = None) -> str:
    rec = rec or _rec()
    cwd = rec.get("cwd") or ""
    if not cwd or not Path(cwd).is_dir():
        raise CliError("folder_missing", f"The session folder no longer exists: {cwd or '(unknown)'}")
    if sub:
        target = (Path(cwd) / sub).resolve()
        if not target.is_dir() or not target.is_relative_to(Path(cwd).resolve()):
            raise CliError("folder_missing", f"'{sub}' is not a folder inside the session folder {cwd}.")
        return str(target)
    return cwd


def _repo(rec: dict | None = None, sub: str | None = None) -> str:
    """The Git repository a session works in. The session folder itself, or - when that folder only
    contains the repository - the one repository inside it, as the app does."""
    rec = rec or _rec()
    cwd = _cwd(rec, sub)
    if sub or gitops.is_repo(cwd):
        return cwd
    found = gitops.repos_under(cwd, [a.get("gitRoot") for a in rec.get("gitAnchors") or [] if a.get("gitRoot")])
    if len(found) == 1:
        return found[0]
    if found:
        names = [Path(f).relative_to(Path(cwd).resolve()).as_posix() for f in found]
        raise CliError("multiple_repos", f"{cwd} is not a Git repository and holds {len(found)} of them.",
                       hint="Pick one with --dir <subfolder>: " + ", ".join(names), details={"repositories": found})
    raise CliError("not_a_git_repo", f"{cwd} is not a Git repository and has none directly inside it.",
                   hint="Diff, branch, commit and PR commands need a Git repository. If it is deeper, pass --dir <subfolder>.")


def _ui(action: str, steps: list, session_id: str | None = "__current__") -> dict:
    if session_id == "__current__":
        session_id = _rec()["sessionId"]
    return ui.perform(action, ui.open_session_steps(session_id) + steps, dry_run=_state["dry_run"])


def _copy(text: str, what: str) -> dict:
    backend = get_backend()
    tool = backend.clipboard_set(text)
    return {"copied": what, "chars": len(text), "lines": text.count("\n") + 1 if text else 0,
            "clipboard_tool": tool, "preview": text[:200]}


def _confirm(yes: bool, what: str) -> None:
    if not yes:
        raise CliError("confirmation_required", f"{what} needs explicit confirmation.",
                       hint="Re-run with --yes once you are sure.", exit_code=2)


# ----------------------------------------------------------------------- root
@click.group(invoke_without_command=True, context_settings=CONTEXT)
@click.option("--json", "as_json", is_flag=True, help="Machine-readable JSON output for every command.")
@click.option("-s", "--session", "session_ref", default=None, help="Session to act on (id, prefix, title text, 'latest').")
@click.option("--project", "project_ref", default=None, help="Project folder (name or path): act on its most recent session.")
@click.option("--dry-run", is_flag=True, help="For UI-automation commands: show the steps without sending input.")
@click.version_option(__version__, prog_name="cli-anything-claude-desktop")
@click.pass_context
def cli(ctx, as_json, session_ref, project_ref, dry_run):
    """Agent-native CLI for Claude Desktop's Code mode (Windows, macOS, Linux).

    Read commands use local session files and need no running app. Commands tagged
    [UI automation] send keyboard input to the app window. Every command takes --json.
    """
    _utf8_stdio()
    _state.update(json=as_json or _state["json"] and _state["repl"], dry_run=dry_run or (_state["dry_run"] and _state["repl"]))
    if session_ref:
        _state["session"] = session_ref
    if project_ref:
        _state["project"] = project_ref
    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


def _group(name: str, help: str) -> click.Group:
    return cli.group(name, help=help, context_settings=CONTEXT)(lambda: None)


app = _group("app", "The Claude Desktop app: install, paths, launch, logs.")
sessions = _group("sessions", "Session list: browse, search, filter, sort, status, switch, new.")
chat = _group("chat", "Conversation: read, send, stop, queue, copy, export, message actions.")
side_chat = _group("side-chat", "Side chats: open, ask, close, list.")
approvals = _group("approvals", "Tool approvals: pending requests, details, history.")
changes = _group("changes", "Code changes: changed files, diff, discard, comments.")
files = _group("files", "Files pane: tree, read, open in editor, reveal, copy path.")
terminal = _group("terminal", "Terminal and run output: commands the session ran.")
browser = _group("browser", "Browser / preview pane: pages, console, screenshots, dev servers.")
git = _group("git", "Git and pull requests: status, branch, commit, push, PR.")
tasks = _group("tasks", "Task list, background tasks, subagents, plan, scheduled tasks.")
connectors = _group("connectors", "MCP servers / connectors seen by a session.")
notifications = _group("notifications", "Sessions that want attention.")
shortcuts_g = _group("shortcuts", "Keyboard shortcuts and menus.")
window = _group("window", "Window layout: state, panes, split view.")
project_g = _group("project", "Project folders: info, memory, instructions.")


# ------------------------------------------------------------------------ app
@cmd(app, "info")
def app_info():
    """Install state, version, OS support and data paths."""
    b = get_backend()
    d = b.describe()
    d.update(version=b.app_version(), running=(b.is_app_running() or bool(store.live_processes())) if b.is_app_installed() else False,
             cli_version=__version__, sessions_found=len(store.load_records()) if store.sessions_root().is_dir() else 0)
    return d


@cmd(app, "paths")
def app_paths():
    """Every path this CLI reads, for this OS."""
    b = get_backend()
    return {"data_dir": str(b.data_dir()), "sessions": str(store.sessions_root()),
            "claude_home": str(b.claude_home()), "transcripts": str(b.claude_home() / "projects"),
            "logs": str(b.logs_dir()), "cli_state": str(Session().path),
            "candidates": [str(c) for c in b.data_dir_candidates()]}


@cmd(app, "launch")
def app_launch():
    """Start Claude Desktop (or bring it forward)."""
    b = get_backend()
    if _state["dry_run"]:
        return {"launched": False, "dry_run": True, "app_path": str(b.app_path()) if b.app_path() else None}
    b.launch_app()
    return {"launched": True, "dry_run": False, "app_path": str(b.app_path())}


@cmd(app, "focus")
def app_focus():
    """Bring the Claude Desktop window to the front."""
    return ui.perform("app focus", [("focus",)], dry_run=_state["dry_run"])


@cmd(app, "logs")
@click.option("--file", "name", default="main.log", show_default=True, help="Log file name.")
@click.option("-n", "--lines", default=40, show_default=True)
@click.option("--grep", "pattern", default="", help="Only lines containing this text.")
def app_logs(name, lines, pattern):
    """Tail an app log (main.log, in-app-browser.log, mcp.log, ...)."""
    d = get_backend().logs_dir()
    path = d / Path(name).name
    if not path.is_file():
        avail = sorted(p.name for p in d.glob("*.log")) if d.is_dir() else []
        raise CliError("log_not_found", f"No log file {path}.", hint="Available: " + (", ".join(avail) or "none"))
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        rows = [ln.rstrip("\r\n") for ln in fh if not pattern or pattern.lower() in ln.lower()]
    rows = rows[-lines:]
    return {"file": str(path), "lines": rows}, "\n".join(rows)


@cmd(app, "doctor")
@click.option("--request-permission", is_flag=True,
              help="Ask the OS to show its own input-permission prompt for this program (macOS). Grants nothing by itself.")
@click.option("--open-settings", type=click.Choice(["accessibility", "screen-recording"]), default=None,
              help="Open that privacy pane of System Settings (macOS) so a person can allow the program.")
def app_doctor(request_permission, open_settings):
    """Check what works on this machine: data, clipboard, git, gh, UI automation, screenshots."""
    import shutil
    b = get_backend()
    checks = [{"check": "official_build", "ok": b.official_build, "detail": b.official_build_note},
              {"check": "app_installed", "ok": b.is_app_installed(), "detail": str(b.app_path() or "not found")},
              {"check": "session_data", "ok": store.sessions_root().is_dir(), "detail": str(store.sessions_root())},
              {"check": "transcripts", "ok": (b.claude_home() / "projects").is_dir(), "detail": str(b.claude_home() / "projects")},
              {"check": "git", "ok": bool(shutil.which("git")), "detail": shutil.which("git") or "not on PATH"},
              {"check": "gh", "ok": bool(shutil.which("gh")), "detail": shutil.which("gh") or "not on PATH (PR commands need it)"}]
    try:
        import pyautogui  # noqa: F401
        lib_ok, lib_detail = b.ui_unsupported_reason() is None, b.ui_unsupported_reason() or "pyautogui importable"
    except Exception as exc:
        lib_ok, lib_detail = False, f"pyautogui not usable ({type(exc).__name__}); pip install 'cli-anything-claude-desktop[ui]'"
    perm = b.ui_permission_status()
    checks.append({"check": "ui_library", "ok": lib_ok, "detail": lib_detail})
    checks.append({"check": "ui_permission", "ok": perm.get("granted") is not False,
                   "granted": perm.get("granted"), "detail": perm.get("detail")})
    checks.append({"check": "ui_automation", "ok": lib_ok and perm.get("granted") is not False,
                   "detail": "ready" if lib_ok and perm.get("granted") else
                   ("ready as far as can be checked on this OS" if lib_ok and perm.get("granted") is None
                    else "not ready: see ui_library and ui_permission")})
    copy_cmds, _ = b._clipboard_commands()
    clip = next((c[0] for c in copy_cmds if shutil.which(c[0])), None)
    checks.append({"check": "clipboard", "ok": bool(clip), "detail": clip or b.clipboard_hint()})
    shot = b.screen_capture_status()
    checks.append({"check": "screenshot_permission", "ok": shot.get("granted") is not False,
                   "granted": shot.get("granted"), "detail": shot.get("detail")})
    out = {"os": b.name, "checks": checks, "permission_note": b.ui_permission_note,
           "permission_holder": b.permission_holder()}
    if request_permission:
        out["permission_request"] = {"requested": False, "dry_run": True} if _state["dry_run"] else b.request_ui_permission()
    if open_settings:
        out["settings_opened"] = None if _state["dry_run"] else b.open_permission_settings(open_settings)
    return out


@cmd(app, "compat")
@click.option("--save-baseline", is_flag=True, help="Remember this app build as checked, so a later update is noticed.")
@click.option("--strict", is_flag=True, help="Exit with code 1 when any check fails.")
@click.option("--problems", is_flag=True, help="Show only checks that did not pass.")
@click.option("--fix", "do_fix", is_flag=True, help="Repair what can be worked out from the data (renamed record fields, renamed message box).")
@click.option("--reset-fixes", is_flag=True, help="Remove every stored adjustment (record fields, message box, shortcuts).")
def app_compat(save_baseline, strict, problems, do_fix, reset_fixes):
    """Check, after an app update, that everything this CLI relies on is still there.

    Read-only. Covers the app version, session files, transcripts, process records, saved
    environments, the links and field names inside the app, and (macOS) the message box.
    'result' is pass, warn or fail; each failed check names the commands it affects.
    Keyboard shortcuts are not covered: they can only be confirmed by pressing them.

    --fix writes only the CLI's own overrides file, never the app's data: it maps a renamed
    session-record field back to the name the CLI reads and learns a renamed message box.
    A moved shortcut is set by hand with 'shortcuts set'.
    """
    from cli_anything.claude_desktop.core import compat, overrides
    if reset_fixes and do_fix:
        raise CliError("usage_error", "Use --fix or --reset-fixes, not both.", exit_code=2)
    before = fixes = None
    if reset_fixes:
        overrides.reset()
    if do_fix:
        before = compat.run(__version__)["summary"]
        fixes = compat.fix()
    data = compat.run(__version__)
    if reset_fixes:
        data["fixes_reset"] = True
    if fixes is not None:
        data["fix"] = dict(fixes, summary_before=before, summary_after=data["summary"])
    if save_baseline:
        if data["result"] == "fail":
            data["baseline_saved"] = False
            data["baseline_note"] = "Not saved: a check failed. A baseline marks a build that works."
        else:
            data["baseline"] = compat.save_baseline(data["app_version"], __version__, data["summary"])
            data["baseline_saved"] = True
    if problems:
        data["checks"] = [c for c in data["checks"] if c["status"] != "pass"]
    if strict and data["result"] == "fail":
        failed = [c for c in data["checks"] if c["status"] == "fail"]
        raise CliError("incompatible_app", f"{len(failed)} compatibility check(s) failed for app {data['app_version']}.",
                       hint="; ".join(f"{c['check']}: {c.get('affects', c['detail'])}" for c in failed)[:600],
                       details=data)
    mark = {"pass": "ok  ", "warn": "WARN", "fail": "FAIL", "unknown": "?   "}
    lines = [f"Result: {data['result']}  (app {data['app_version']}, verified against {data['verified_app_version']})"]
    lines += [f"{mark[c['status']]} {c['check']}: {c['detail']}" + (f"  -> affects: {c['affects']}" if c.get("affects") else "")
              for c in data["checks"]]
    for f in (data.get("fix") or {}).get("applied", []):
        lines.append(f"FIXED {f['fix']}: {f['detail']}")
    for f in (data.get("fix") or {}).get("needs_a_person", []):
        lines.append(f"TODO  {f['problem']} {f['do']}")
    lines.append(data["not_checked"])
    return data, "\n".join(lines)


# ------------------------------------------------------------------- sessions
@cmd(sessions, "list")
@click.option("-q", "--query", default="", help="Search title, folder and summary.")
@click.option("--status", default="", help="working | needs_input | failed | idle | archived")
@click.option("--project", "proj", default="", help="Folder name or path fragment.")
@click.option("--all", "include_archived", is_flag=True, help="Include archived sessions.")
@click.option("--archived", "only_archived", is_flag=True, help="Only archived sessions.")
@click.option("--pinned/--not-pinned", default=None, help="Only pinned / only unpinned.")
@click.option("--sort", default="recency", show_default=True, help="recency | created | name | project")
@click.option("--asc", is_flag=True, help="Ascending order.")
@click.option("--group-by", default="none", show_default=True, help="none | project | status")
@click.option("--limit", default=0, help="Maximum rows (0 = all).")
def sessions_list(query, status, proj, include_archived, only_archived, pinned, sort, asc, group_by, limit):
    """Browse, search, filter, sort and group sessions."""
    rows = store.list_sessions(query=query, status=status, project=proj, include_archived=include_archived,
                               only_archived=only_archived, pinned=pinned, sort=sort, ascending=asc, limit=limit)
    cols = lambda r: {k: r[k] for k in ("id", "title", "status", "project", "pinned", "last_activity_at")}
    if group_by != "none":
        groups = store.group_sessions(rows, group_by)
        human = "\n\n".join(f"[{g}]\n" + _human([cols(r) for r in rs]) for g, rs in groups.items())
        return {"count": len(rows), "group_by": group_by, "groups": groups}, human
    return {"count": len(rows), "group_by": "none", "sessions": rows}, _human([cols(r) for r in rows])


@cmd(sessions, "show", session=True)
def sessions_show():
    """Full details of one session."""
    return store.session_detail(_rec())


@cmd(sessions, "status", session=True)
@click.option("--dialogs", "with_dialogs", is_flag=True, help="Also read the dialogs the app window is showing.")
def sessions_status(with_dialogs):
    """Status of one session, and for needs_input: why it waits and since when.

    'needs_input_reasons' lists every cause the files show (tool approval, an interrupted turn, a
    question in the reply, an untrusted folder). 'app_dialog_or_unknown' means the app is showing
    something that is not on disk: read it with --dialogs or 'window dialogs'.
    """
    rec = _rec()
    row = store.summarize(rec, store.live_processes(), store.pinned_ids())
    pending = _conv(rec).pending_tool_calls()
    status = row["status"]
    out = {"id": row["id"], "title": row["title"], "status": status, "live": row["live"],
           "pending_tool_calls": [transcript.public_tool(c) for c in pending],
           "summary": row["summary"], "needs_action": row["needs_action"]}
    out.update(_blockers(rec, row, pending))
    if with_dialogs:
        out["app_dialogs"] = _window_dialogs()
    return out


def _blockers(rec: dict, row: dict, pending: list) -> dict:
    """Why a session waits: every cause the files show, and since when. Empty for other statuses."""
    if row["status"] != "needs_input":
        return {"needs_input_reasons": [], "needs_input_since": None}
    proc = store.live_processes().get(rec["sessionId"]) or {}
    reasons = []
    if pending:
        reasons.append({"reason": "tool_approval", "detail": f"{len(pending)} tool call(s) have no result yet; see 'approvals list'."})
    if rec.get("interruptedAwaitingPerson"):
        reasons.append({"reason": "interrupted", "detail": "The turn was interrupted and waits for a person."})
    if row["needs_action"]:
        reasons.append({"reason": "reply_asks_something", "detail": row["needs_action"]})
    if store.workspace_trusted(rec.get("cwd") or "") is False:
        reasons.append({"reason": "workspace_trust", "who_answers": "a person",
                        "detail": f"The folder {rec.get('cwd')} is not recorded as trusted: the app shows "
                                  "'Trust this workspace?' and waits. That is a permission decision for a person."})
    if not reasons:
        reasons.append({"reason": "app_dialog_or_unknown",
                        "detail": "Nothing in the session's files explains the wait. The app is most likely showing a "
                                  "dialog that is not written to disk (workspace trust, a model safeguard choice, a sign-in "
                                  "or permission prompt). Run 'window dialogs' to read it or 'window screenshot' to see it."})
    since = proc.get("statusUpdatedAt") or proc.get("updatedAt")
    if isinstance(since, (int, float)):
        since = store.iso(since)
    if not since:
        paths = store.session_transcripts(rec)
        try:
            since = store.iso(paths[-1].stat().st_mtime * 1000) if paths else None
        except OSError:
            since = None
    waited = None
    if since:
        try:
            from datetime import datetime
            waited = round(time.time() - datetime.fromisoformat(str(since).replace("Z", "+00:00")).timestamp())
        except ValueError:
            pass
    return {"needs_input_reasons": reasons, "needs_input_since": since, "waiting_seconds": waited}


def _window_dialogs() -> dict:
    """Dialogs and known prompts on screen, read from the accessibility tree (nothing is pressed)."""
    b = get_backend()
    nodes = b.window_nodes()
    if nodes is None:
        perm = b.ui_permission_status()
        return {"readable": False, "count": None, "dialogs": [],
                "detail": ("The window cannot be read: " + (perm.get("detail") or "") if perm.get("granted") is False
                           else f"Reading the window is not supported or the app is not running on {b.display_name}."),
                "hint": "Use 'window screenshot' to see the window instead."}
    found = dialogs.find_dialogs(nodes)
    return {"readable": True, "count": len(found), "dialogs": found, "elements_read": len(nodes), "scope": "window",
            "note": "These are whatever the app window shows now. They are not tied to one session: a dialog can belong "
                    "to another session or to a new-session draft."}


@cmd(sessions, "search")
@click.argument("query")
@click.option("--all", "include_archived", is_flag=True, help="Search archived sessions too.")
@click.option("--limit", default=20, show_default=True)
def sessions_search(query, include_archived, limit):
    """Search the text of every session's conversation."""
    hits = []
    for rec in store.load_records():
        if rec.get("isArchived") and not include_archived:
            continue
        found = _conv(rec).search(query)
        if found or query.lower() in (rec.get("title") or "").lower():
            hits.append({"id": rec["sessionId"], "title": rec.get("title"), "matches": len(found),
                         "first": found[0]["snippet"] if found else ""})
    hits.sort(key=lambda h: h["matches"], reverse=True)
    return {"query": query, "count": len(hits), "sessions": hits[:limit]}, _human(hits[:limit])


@cmd(sessions, "use")
@click.argument("ref")
def sessions_use(ref):
    """Remember a session as the default for later commands (CLI state only)."""
    rec = store.find_record(ref)
    Session().use(rec["sessionId"])
    return {"current": rec["sessionId"], "title": rec.get("title")}


@cmd(sessions, "current")
def sessions_current():
    """Show the session remembered by 'sessions use'."""
    s = Session()
    return {"current": s.current, "can_undo": bool(s.undo_stack), "can_redo": bool(s.redo_stack)}


@cmd(sessions, "undo")
def sessions_undo():
    """Go back to the previously selected default session (CLI state only)."""
    return {"current": Session().undo()}


@cmd(sessions, "redo")
def sessions_redo():
    """Redo a 'sessions undo' (CLI state only)."""
    return {"current": Session().redo()}


@cmd(sessions, "link", session=True)
def sessions_link():
    """Print the deep link that opens a session in the app."""
    rec = _rec()
    return {"id": rec["sessionId"], "link": ui.session_link(rec["sessionId"])}, ui.session_link(rec["sessionId"])


@cmd(sessions, "copy", session=True)
@click.option("--what", type=click.Choice(["id", "link", "info"]), default="id", show_default=True)
def sessions_copy(what):
    """Copy a session's id, link or info to the clipboard."""
    rec = _rec()
    text = {"id": rec["sessionId"], "link": ui.session_link(rec["sessionId"]),
            "info": json.dumps(store.session_detail(rec), indent=2, ensure_ascii=False)}[what]
    return _copy(text, f"session {what}")


@cmd(sessions, "switch", session=True, tag="[deep link]")
def sessions_switch():
    """Open a session in the app window."""
    rec = _rec()
    return ui.perform("sessions switch", [("link", ui.session_link(rec["sessionId"]))], dry_run=_state["dry_run"])


def _pick_project(ref: str) -> str:
    """Folder of an existing project, by name, path or unique part of either."""
    rows = project.list_projects()
    low = ref.lower()
    hits = [r for r in rows if r["cwd"] == ref or r["name"].lower() == low] or \
           [r for r in rows if low in r["cwd"].lower()]
    if len(hits) == 1:
        return hits[0]["cwd"]
    if not hits:
        raise CliError("project_not_found", f"No project matches '{ref}'.",
                       hint="Run 'sessions workspaces' to see the folders, or pass --folder <path>.")
    raise CliError("ambiguous_project", f"'{ref}' matches {len(hits)} projects.",
                   hint="Use the full path. Matches: " + "; ".join(h["cwd"] for h in hits[:8]))


def _pick_preset(ref: str) -> dict:
    rows = store.presets()
    low = ref.lower()
    hits = [r for r in rows if r.get("id") == ref or (r.get("name") or "").lower() == low] or \
           [r for r in rows if low in (r.get("name") or "").lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise CliError("preset_not_found", f"No saved environment matches '{ref}'.",
                       hint="Run 'sessions presets' to see them.")
    raise CliError("ambiguous_preset", f"'{ref}' matches {len(hits)} saved environments.",
                   hint="Matches: " + "; ".join(str(h.get("name")) for h in hits[:8]))


def _new_session_link(folders: list[str], attach: list[str], prompt: str = "") -> str:
    """The app's own link for "new Code session here": no file dialog is involved."""
    from urllib.parse import quote, urlencode
    pairs = [("folder", f) for f in folders] + [("file", f) for f in attach]
    if prompt:
        pairs.append(("q", prompt))
    return "claude://code/new" + ("?" + urlencode(pairs, quote_via=quote) if pairs else "")


def _existing(path: str, what: str, want_dir: bool) -> str:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    p = p.resolve()
    if (want_dir and not p.is_dir()) or (not want_dir and not p.is_file()):
        raise CliError("folder_missing" if want_dir else "file_missing",
                       f"{what} not found: {p}. Nothing was opened.")
    return str(p)


@cmd(sessions, "new", tag=UI_TAG)
@click.option("--folder", "folders", multiple=True, help="Folder to start the session in (repeatable). Uses the app's own link, no file dialog.")
@click.option("--project", "project_ref", default=None, help="An existing project: name, path or unique part (see 'sessions workspaces').")
@click.option("--preset", "preset_ref", default=None, help="A saved environment by name or id: starts in its folder.")
@click.option("--file", "attach", multiple=True, help="File to attach to the new session's first message (repeatable).")
@click.option("--prompt", default="", help="First prompt to send.")
@click.option("--prefill", is_flag=True, help="Put --prompt in the message box without sending it (a draft).")
@click.option("--environment", "env_n", type=click.IntRange(1, 9), help="Pick environment N on the new-session screen (Local, SSH, Cloud, ...).")
@click.option("--model-item", type=click.IntRange(1, 9), help="Pick item N in the model menu.")
@click.option("--wait-session", default=20.0, show_default=True, help="After sending the prompt: seconds to wait for the new session to appear.")
@click.option("--worktree", is_flag=True, help="Not automatable: the Worktree toggle has no shortcut.")
@click.option("--branch", default=None, help="Not automatable: the branch picker has no shortcut.")
def sessions_new(folders, project_ref, preset_ref, attach, prompt, prefill, env_n, model_item, wait_session, worktree, branch):
    """Open the new-session screen in a chosen folder, project or saved environment; optionally send the first prompt.

    The folder is passed with the app's own "new session here" link, so no file dialog is used.
    Without --prompt the result is a draft: the app creates a session only when its first message is sent.
    """
    if worktree or branch:
        raise not_automatable("sessions new --worktree/--branch",
                              "the Worktree and branch controls have no shortcut and no link parameter",
                              "open the new-session screen (this command without those options), toggle Worktree "
                              "or pick the branch, then type the prompt.")
    if prefill and not prompt:
        raise CliError("usage_error", "--prefill needs --prompt. Nothing was opened.", exit_code=2)
    chosen = [_existing(f, "Folder", True) for f in folders]
    source = "folder" if chosen else None
    preset = None
    if project_ref:
        chosen.append(_existing(_pick_project(project_ref), "Project folder", True))
        source = "project"
    if preset_ref:
        preset = _pick_preset(preset_ref)
        if not preset.get("cwd"):
            raise CliError("preset_has_no_folder", f"The saved environment '{preset.get('name')}' ({preset.get('kind')}) has no local folder.",
                           hint="Pick it on the new-session screen with --environment N instead.")
        chosen.append(_existing(preset["cwd"], "Saved environment folder", True))
        source = "preset"
    chosen = list(dict.fromkeys(chosen))
    files_ = [_existing(f, "File", False) for f in attach]
    if chosen or files_ or prefill:
        steps = [("link", _new_session_link(chosen, files_, prompt if prefill else "")), ("wait", 1.5)]
        route = "link"
    else:
        steps = [("focus",), ("wait", 0.6), ui.shortcut("new-session"), ("wait", 0.8)]
        route = "shortcut"
    if env_n:
        steps += [ui.shortcut(f"environment-{env_n}"), ("wait", 0.4)]
    if model_item:
        steps += [ui.shortcut("model-menu"), ("wait", 0.3), ui.shortcut(f"menu-item-{model_item}"), ("wait", 0.3)]
    sending = bool(prompt) and not prefill
    if sending:
        steps += _send_steps(prompt)
    known = {r["sessionId"] for r in store.load_records()} if store.sessions_root().is_dir() else set()
    result = ui.perform("sessions new", steps, dry_run=_state["dry_run"])
    trust = {f: store.workspace_trusted(f) for f in chosen}
    result.update(route=route, folders=chosen, chosen_by=source, files=files_, prompt_sent=sending and result["executed"],
                  workspace_trusted=trust, workspace_trust_source="claude_code_record",
                  session_created=False, session_id=None)
    if preset:
        result["preset"] = {"name": preset.get("name"), "model": preset.get("model"), "effort": preset.get("effort"),
                            "note": "Only the preset's folder is applied by the link; its model and effort are not."}
    notes = []
    if any(v is False for v in trust.values()):
        notes.append("The folder is not recorded as trusted: the app will ask 'Trust this workspace?' and a person has "
                     "to answer. Until then the session shows needs_input with no pending tool call.")
    elif chosen:
        notes.append("workspace_trusted comes from Claude Code's record. Claude Desktop keeps its own decision and can "
                     "still ask 'Trust this workspace?' for a folder it has not started a session in; a person answers it.")
    if files_:
        notes.append("--file is passed to the app's link, but a live check did not see the attachment on the "
                     "new-session screen: confirm it in the app before relying on it.")
    if not result["executed"]:
        return result
    if not sending:
        result["draft"] = True
        notes.append("This is a draft: the app creates the session when the first message is sent (send it with "
                     "'sessions new ... --prompt', or type it). Nothing is listed by 'sessions list' until then.")
    else:
        def created():
            for r in store.load_records():
                if r["sessionId"] not in known and (not chosen or r.get("cwd") in chosen or r.get("originCwd") in chosen):
                    return r
            return None
        rec = store.wait_for(created, wait_session, 1.0)
        if rec:
            result.update(session_created=True, session_id=rec["sessionId"], verified=True)
            notes.append("The new session exists; pass its id with -s to the other commands.")
        else:
            result["verified"] = False
            notes.append(f"No new session appeared within {wait_session:g} seconds. The prompt may still be in the "
                         "message box or the app may be showing a dialog: run 'window dialogs' or 'window screenshot' "
                         "before retrying.")
    result["note"] = " ".join(notes) or result.get("note")
    return result


@cmd(sessions, "workspaces")
@click.option("-q", "--query", default="", help="Only entries whose name or folder contains this text.")
def sessions_workspaces(query):
    """Everything 'sessions new' can start in: project folders, saved environments and trusted folders."""
    rows: dict[str, dict] = {}
    for pr in project.list_projects():
        rows[pr["cwd"]] = {"folder": pr["cwd"], "name": pr["name"], "kinds": ["project"], "sessions": pr["sessions"],
                           "last_activity_at": pr["last_activity_at"], "preset": None}
    for ps in store.presets():
        if not ps.get("cwd"):
            continue
        row = rows.setdefault(ps["cwd"], {"folder": ps["cwd"], "name": Path(ps["cwd"]).name, "kinds": [], "sessions": 0,
                                          "last_activity_at": ps.get("last_used_at"), "preset": None})
        row["kinds"].append("preset")
        row["preset"] = ps.get("name")
    for folder in store.trusted_folders():
        row = rows.setdefault(folder, {"folder": folder, "name": Path(folder).name, "kinds": [], "sessions": 0,
                                       "last_activity_at": None, "preset": None})
        row["kinds"].append("trusted")
    out = []
    for row in rows.values():
        row["exists"] = Path(row["folder"]).is_dir()
        row["trusted"] = store.workspace_trusted(row["folder"])
        row["start_with"] = f"sessions new --folder {shlex.quote(row['folder'])}"
        if not query or query.lower() in row["folder"].lower() or query.lower() in (row["preset"] or "").lower():
            out.append(row)
    out.sort(key=lambda r: r["last_activity_at"] or "", reverse=True)
    environments = [p for p in store.presets() if not p.get("cwd")]
    return {"count": len(out), "workspaces": out, "environments_without_folder": environments}, \
        _human([{k: r[k] for k in ("name", "folder", "kinds", "sessions", "trusted", "exists")} for r in out])


def _simple_ui(group, name, shortcut_name, doc, needs_session=True):
    @cmd(group, name, session=needs_session, tag=UI_TAG, help=doc)
    def _f():
        return _ui(f"{group.name} {name}", [ui.shortcut(shortcut_name)],
                   "__current__" if needs_session and (_state["session"] or Session().current) else None)
    return _f


_simple_ui(sessions, "next", "next-session", "Go to the next session.", needs_session=False)
_simple_ui(sessions, "previous", "previous-session", "Go to the previous session.", needs_session=False)
_simple_ui(sessions, "close", "close-session", "Close the session view (the session itself is kept).")


def _na(group, name, reason, manual, doc, args=()):
    def _f(**_kw):
        raise not_automatable(f"{group.name} {name}", reason, manual)
    _f.__doc__ = doc
    for a in args:
        _f = click.argument(a, required=False)(_f)
    return cmd(group, name, session=True, tag=NA_TAG)(_f)


ROW_MENU = "it lives in the session row's hover menu, which has no shortcut, link or file route"
_na(sessions, "pin", ROW_MENU, "hover the session in the sidebar and drag it to Pinned, or use the row menu.", "Pin a session.")
_na(sessions, "unpin", ROW_MENU, "open the pinned session's row menu and unpin it.", "Unpin a session.")
_na(sessions, "archive", ROW_MENU, "hover the session, open the row menu and choose Archive.", "Archive a session.")
_na(sessions, "unarchive", ROW_MENU, "open View all > Archived and unarchive it.", "Unarchive a session.")
_na(sessions, "rename", "the title is edited in place in the title bar", "click the session title in the title bar and type the new name.", "Rename a session.", args=("title",))
_na(sessions, "delete", ROW_MENU + "; deleting is also destructive", "open the session's row menu, choose Delete and confirm.", "Delete a session.")
_na(sessions, "mark-unread", ROW_MENU, "click the status dot on the session row.", "Mark a session unread.")
_na(sessions, "fork", "Fork is in the session menu", "open the session menu and choose Fork session.", "Fork a session into a new one.")
_na(sessions, "move", "moving between sidebar sections is a drag or row-menu action", "drag the session to the section, or use Move to section.", "Move a session to a sidebar section.", args=("section",))
_na(sessions, "remote-control", "the Remote Control switch is in the Environment card", "open the session details panel and use the Remote Control switch.", "Turn Remote Control on or off.")


@cmd(sessions, "sections")
def sessions_sections():
    """Sidebar sections with their sort and visibility (read from app preferences)."""
    return {"sections": store.sections(), "pinned": store.pinned_ids()}


@cmd(sessions, "projects")
def sessions_projects():
    """Project folders that have sessions (the sidebar's folder grouping)."""
    rows = project.list_projects()
    return {"count": len(rows), "projects": rows}, _human(rows)


@cmd(sessions, "presets")
def sessions_presets():
    """Saved environments offered on the new-session screen."""
    rows = store.presets()
    return {"count": len(rows), "presets": rows}, _human(rows)


@cmd(sessions, "usage", session=True)
@click.option("--total", is_flag=True, help="Add up every session instead of reading one.")
@click.option("--project", "proj", default="", help="With --total: only sessions in this folder (name or path part).")
@click.option("--all", "include_archived", is_flag=True, help="With --total: include archived sessions.")
def sessions_usage(total, proj, include_archived):
    """Cost, tokens and context size of a session, or the total over all sessions.

    A value the files do not hold is null, not 0: 'cost_known' false means unknown, not free.
    """
    if not total:
        return _conv().usage()
    rows, cost, unknown = [], 0.0, 0
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0}
    for row in store.list_sessions(project=proj, include_archived=include_archived):
        u = _conv(store.find_record(row["id"])).usage()
        if u["cost_known"]:
            cost += u["cost_usd"]
        else:
            unknown += 1
        for k in tokens:
            tokens[k] += (u["tokens"] or {}).get(k, 0)
        rows.append({"id": row["id"], "title": row["title"], "project": row["project"], "cost_usd": u["cost_usd"],
                     "cost_known": u["cost_known"], "tokens": u["tokens"], "usage_source": u["usage_source"]})
    rows.sort(key=lambda r: r["cost_usd"] or 0, reverse=True)
    known = len(rows) - unknown
    return {"sessions": len(rows), "cost_usd": round(cost, 6) if known else None, "sessions_with_known_cost": known,
            "sessions_with_unknown_cost": unknown, "cost_is_complete": unknown == 0 and bool(rows), "tokens": tokens,
            "by_session": rows,
            "note": ("No session in this selection has a recorded cost: the total is unknown (null), not zero." if rows and not known
                     else "cost_usd adds up only the sessions whose cost is recorded." if unknown else "")}, \
        _human([{k: r[k] for k in ("id", "title", "cost_usd", "usage_source")} for r in rows])


@cmd(sessions, "lineage", session=True)
def sessions_lineage():
    """Where a session came from: fork source, starting session, earlier titles, children."""
    rec = _rec()
    sid = rec["sessionId"]
    kids = [{"id": r["sessionId"], "title": r.get("title")} for r in store.load_records()
            if r.get("forkedFromSessionId") == sid or (isinstance(r.get("spawnedFrom"), dict) and r["spawnedFrom"].get("sessionId") == sid)]
    return {"id": sid, "forked_from": rec.get("forkedFromSessionId"), "started_by": store.summarize(rec, {}, [])["started_by"],
            "previous_titles": rec.get("previousTitles") or [], "titles_in_transcript": _conv(rec).titles(), "children": kids}


@cmd(sessions, "artifacts", session=True)
def sessions_artifacts():
    """Artifacts the session published (Artifacts pane)."""
    rows = _conv().artifacts()
    return {"count": len(rows), "artifacts": rows}, _human(rows)


@cmd(sessions, "deleted")
def sessions_deleted():
    """Ids of sessions that were deleted (tombstones left by the app)."""
    return {"deleted": store.deleted_ids()}


@cmd(sessions, "export", session=True)
@click.option("-o", "--output", required=True, type=click.Path(), help="File or folder to write.")
@click.option("--format", "fmt", default="markdown", show_default=True, help="markdown | text | json | zip")
@click.option("--overwrite", is_flag=True)
@click.option("--thinking", is_flag=True, help="Include thinking blocks.")
def sessions_export(output, fmt, overwrite, thinking):
    """Export a session transcript to a file."""
    return export_mod.export(_rec(), Path(output), fmt, overwrite=overwrite, thinking=thinking)


# ----------------------------------------------------------------------- chat
@cmd(chat, "read", session=True)
@click.option("--offset", default=0, help="Skip this many messages from the top.")
@click.option("--limit", default=0, help="Maximum messages (0 = all).")
@click.option("--tail", default=0, help="Only the last N messages.")
@click.option("--reverse", is_flag=True, help="Newest first (bottom to top).")
@click.option("--role", type=click.Choice(["user", "assistant"]), default=None)
@click.option("--view", type=click.Choice(["normal", "thinking", "verbose"]), default="normal", show_default=True,
              help="Like the app's transcript views: verbose adds tool inputs and results.")
@click.option("--max-chars", default=0, help="Truncate each message text (0 = full).")
def chat_read(offset, limit, tail, reverse, role, view, max_chars):
    """Read the conversation in order (scroll with --offset/--limit/--tail/--reverse)."""
    conv = _conv()
    msgs = [m for m in conv.messages if not role or m["role"] == role]
    total = len(msgs)
    if tail:
        msgs = msgs[-tail:]
    msgs = msgs[offset:]
    if limit:
        msgs = msgs[:limit]
    if reverse:
        msgs = list(reversed(msgs))
    out = [transcript.public_message(m, verbose=view == "verbose", thinking=view != "normal", max_chars=max_chars) for m in msgs]
    human = "\n\n".join(f"[{m['index']}] {'You' if m['role'] == 'user' else 'Claude'}:\n{m['text']}"
                        + "".join(f"\n  > tool {c['name']}: {c['summary']}" for c in m["tool_calls"]) for m in out)
    return {"total": total, "returned": len(out), "view": view, "messages": out}, human


@cmd(chat, "turns", session=True)
@click.option("--max-chars", default=0, help="Truncate prompt and reply text (0 = full).")
def chat_turns(max_chars):
    """One row per prompt with Claude's full reply to it (what the app shows per turn)."""
    turns: dict[int, dict] = {}
    for m in _conv().messages:
        t = turns.setdefault(m["turn"], {"turn": m["turn"], "prompt_index": None, "prompt": "", "origin": None,
                                         "reply": "", "reply_indexes": [], "tool_calls": 0, "finished": False})
        if m["role"] == "user":
            t.update(prompt_index=m["index"], prompt=m["text"], origin=m.get("origin"))
        else:
            if m["text"]:
                t["reply"] = (t["reply"] + "\n\n" + m["text"]).strip()
            t["reply_indexes"].append(m["index"])
            t["tool_calls"] += len(m["tool_calls"])
            t["finished"] = m.get("stop_reason") == "end_turn"
    rows = [t for t in turns.values() if t["turn"] > 0]
    if max_chars:
        for t in rows:
            t["prompt"], t["reply"] = t["prompt"][:max_chars], t["reply"][:max_chars]
    human = "\n\n".join(f"--- turn {t['turn']} ---\nYou: {t['prompt']}\nClaude: {t['reply']}" for t in rows)
    return {"count": len(rows), "turns": rows}, human


@cmd(chat, "show", session=True, numeric=True)
@click.argument("message", default="last")
@click.option("--view", type=click.Choice(["normal", "thinking", "verbose"]), default="verbose", show_default=True)
def chat_show(message, view):
    """Show one message in full (index, negative index, uuid, last, last-user, last-assistant)."""
    m = _conv().message(message)
    return transcript.public_message(m, verbose=view == "verbose", thinking=view != "normal")


@cmd(chat, "prompts", session=True)
def chat_prompts():
    """Index of your prompts (jump to next / previous prompt)."""
    rows = [{"index": m["index"], "turn": m["turn"], "timestamp": m["timestamp"], "origin": m.get("origin"),
             "text": m["text"][:160]} for m in _conv().messages if m["role"] == "user"]
    return {"count": len(rows), "prompts": rows}, _human(rows)


@cmd(chat, "tools", session=True)
@click.option("--name", default="", help="Only tools whose name contains this text.")
@click.option("--pending", is_flag=True, help="Only calls without a result yet.")
def chat_tools(name, pending):
    """List tool calls (collapsed view)."""
    rows = [transcript.public_tool(c) for c in _conv().tool_calls
            if (not name or name.lower() in c["name"].lower()) and (not pending or not c["done"])]
    return {"count": len(rows), "tool_calls": rows}, _human(rows)


@cmd(chat, "tool", session=True, numeric=True)
@click.argument("ref")
@click.option("--max-chars", default=0, help="Truncate the result (0 = full).")
def chat_tool(ref, max_chars):
    """Expand one tool call: input, result, permission decision."""
    return transcript.public_tool(_conv().tool_call(ref), full=True, max_chars=max_chars)


@cmd(chat, "thinking", session=True, numeric=True)
@click.argument("message", default="last-assistant")
def chat_thinking(message):
    """Thinking blocks of a message (Thinking view)."""
    m = _conv().message(message)
    return {"index": m["index"], "thinking": m["thinking"]}, "\n\n".join(m["thinking"]) or "(no thinking recorded)"


@cmd(chat, "find", session=True)
@click.argument("query")
@click.option("--regex", is_flag=True)
@click.option("--tools", "include_tools", is_flag=True, help="Also search tool inputs and results.")
def chat_find(query, regex, include_tools):
    """Find text inside a session (Find in window)."""
    hits = _conv().search(query, regex=regex, include_tools=include_tools)
    return {"query": query, "count": len(hits), "matches": hits}, _human(hits)


@cmd(chat, "code-blocks", session=True)
@click.option("--message", default=None, help="Only blocks of this message.")
def chat_code_blocks(message):
    """List code blocks in the conversation."""
    conv = _conv()
    rows = conv.code_blocks(conv.message(message) if message else None)
    return {"count": len(rows), "code_blocks": rows}, _human([{k: (v if k != "code" else v[:60]) for k, v in r.items()} for r in rows])


@cmd(chat, "copy-message", session=True, numeric=True)
@click.argument("message", default="last-assistant")
def chat_copy_message(message):
    """Copy one message's text to the clipboard (Copy message)."""
    m = _conv().message(message)
    out = _copy(m["text"], "message")
    out["message_index"] = m["index"]
    return out


@cmd(chat, "copy-code", session=True, numeric=True)
@click.argument("block", type=int, default=-1)
@click.option("--message", default=None, help="Count blocks inside this message only.")
def chat_copy_code(block, message):
    """Copy a code block to the clipboard (Copy code). BLOCK is 1-based; -1 is the last."""
    conv = _conv()
    blocks = conv.code_blocks(conv.message(message) if message else None)
    if not blocks:
        raise CliError("no_code_blocks", "There are no code blocks to copy.")
    idx = block - 1 if block > 0 else len(blocks) + block
    if block == 0 or not 0 <= idx < len(blocks):
        raise CliError("code_block_not_found", f"Code block {block} is out of range (1..{len(blocks)}).")
    out = _copy(blocks[idx]["code"], "code block")
    out.update(block_index=blocks[idx]["index"], language=blocks[idx]["language"], message_index=blocks[idx]["message_index"])
    return out


@cmd(chat, "copy-transcript", session=True)
@click.option("--format", "fmt", type=click.Choice(["markdown", "text", "json"]), default="markdown", show_default=True)
def chat_copy_transcript(fmt):
    """Copy the whole transcript to the clipboard."""
    return _copy(export_mod.render(_rec(), fmt), f"transcript ({fmt})")


@cmd(chat, "export", session=True)
@click.option("-o", "--output", required=True, type=click.Path())
@click.option("--format", "fmt", default="markdown", show_default=True, help="markdown | text | json | zip")
@click.option("--overwrite", is_flag=True)
def chat_export(output, fmt, overwrite):
    """Export the transcript to a file (same as 'sessions export')."""
    return export_mod.export(_rec(), Path(output), fmt, overwrite=overwrite)


@cmd(chat, "queue", session=True)
def chat_queue():
    """Messages queued while Claude was busy, and the queue history."""
    return _conv().queue()


@cmd(chat, "checkpoints", session=True)
def chat_checkpoints():
    """File checkpoints that Rewind can restore."""
    rows = _conv().checkpoints()
    return {"count": len(rows), "checkpoints": rows}, _human(rows)


@cmd(chat, "wait", session=True)
@click.option("--timeout", default=300.0, show_default=True, help="Seconds to wait.")
@click.option("--after", "after_index", default=0, help="Wait for a reply after this message index.")
def chat_wait(timeout, after_index):
    """Wait until Claude has finished replying, then return the reply."""
    rec = _rec()

    def done():
        conv = _conv(rec)
        if not conv.messages:
            return None
        last = conv.messages[-1]
        proc = store.live_processes().get(rec["sessionId"])
        busy = bool(proc and proc.get("status") == "busy")
        if (last["role"] == "assistant" and last["index"] > after_index and last["text"]
                and not conv.pending_tool_calls() and not busy and last.get("stop_reason") in ("end_turn", "stop_sequence", None)):
            return last
        return None

    last = store.wait_for(done, timeout, 1.5)
    if last is None:
        raise CliError("timeout", f"No finished reply within {timeout:.0f} seconds.",
                       hint="Check 'sessions status'; the session may be waiting for an approval.", exit_code=5)
    return transcript.public_message(last)


def _send_steps(text: str, focus: bool = True, send: str = "send", repeat_send: bool = False,
                append: bool = False) -> list:
    """Type text into the message box and send it.

    Opening a session does not move keyboard focus: if the Browser address bar or the Terminal
    pane had it, a paste would land there. So the app's own "Focus the message box" shortcut is
    pressed first, and the run stops before pasting when the OS reports that a page, not a text
    field, still has focus. Both are mitigations, not proof; callers verify the transcript.

    The message box must be empty before the paste (unless append) and must hold the text after
    it; both are checked where the OS can read the field, so a paste that arrives as a stray letter
    is not sent.

    repeat_send presses the send key twice: for slash commands the first Enter only picks the
    command from the autocomplete list.
    """
    lead = [ui.shortcut("focus-prompt"), ("wait", 0.3)] if focus else []
    empty = [] if append else [("composer_empty",)]  # a leftover from a failed send would be sent twice
    steps = [("no_dialog",)] + lead + [("text_focus",)] + empty + [("paste", text), ("wait", 0.2), ("verify_paste", text),
                                                 ("text_focus",), ui.shortcut(send)]
    if repeat_send:
        steps += [("wait", 0.4), ("text_focus",), ui.shortcut(send)]
    return steps


def _transcript_marks(rec: dict) -> dict:
    """Size of each transcript file of the session, to read only what is written afterwards."""
    marks = {}
    for p in store.session_transcripts(rec):
        try:
            marks[str(p)] = p.stat().st_size
        except OSError:
            pass
    return marks


def _written_since(rec: dict, marks: dict) -> str:
    """Raw transcript text written after `marks` was taken (new files count from their start)."""
    out = []
    for p in store.session_transcripts(rec):
        try:
            with open(p, "rb") as fh:
                fh.seek(marks.get(str(p), 0))
                out.append(fh.read().decode("utf-8", "replace"))
        except OSError:
            pass
    return "".join(out)


def _command_recorded(written: str, command: str) -> bool:
    """True when a complete user record in `written` is the app's own record of this slash command.

    The app records a slash command as a user message whose text starts with <command-name>/x</command-name>.
    An assistant message that merely quotes that marker does not count.
    """
    marker = f"<command-name>/{command}</command-name>"
    for line in written.splitlines():
        if marker not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue  # a half-written or cut line
        if not isinstance(record, dict) or record.get("type") != "user":
            continue
        content = (record.get("message") or {}).get("content")
        texts = [content] if isinstance(content, str) else [
            b.get("text", "") for b in (content or []) if isinstance(b, dict) and b.get("type") == "text"]
        if any(t.lstrip().startswith(marker) for t in texts if isinstance(t, str)):
            return True
    return False


def _confirm_command(rec: dict, result: dict, marks: dict, command: str, timeout: float = 10.0) -> dict:
    """After a slash command: look for the command's own record in what the transcript gained.

    verified true = the command record is there; false = nothing was written at all;
    null = something was written, but not this command (activity is not proof).
    """
    if not result.get("executed"):
        return result
    found = bool(store.wait_for(lambda: _command_recorded(_written_since(rec, marks), command), timeout, 1.0))
    activity = found or bool(_written_since(rec, marks))
    result["transcript_activity"] = activity
    result["command_recorded"] = found
    if found:
        result.update(verified=True, note=f"The transcript recorded the command /{command}.")
    elif activity:
        result.update(verified=None,
                      note=f"The transcript gained new records within {timeout:g} seconds, but not the command "
                           f"/{command}. That is not proof it ran: look at the app before retrying.")
    else:
        result.update(verified=False,
                      note=f"Nothing was written to the transcript within {timeout:g} seconds: the command may still "
                           "be sitting in the message box. Look at the app before retrying.")
    return result


_REMINDERS = re.compile(r"^(?:\s*<system-reminder>.*?</system-reminder>)+\s*", re.DOTALL)


def _typed_text(recorded: str) -> str:
    """A recorded prompt without what the app puts in front of it.

    The first message of a forked session is recorded as <system-reminder>...</system-reminder> + the
    typed text, so the record never equals what was typed.
    """
    return _REMINDERS.sub("", get_backend().normalize_newlines(recorded), count=1).strip()


def _find_prompt(rec: dict, text: str, after: int, appended: bool = False) -> dict | None:
    """The user message with exactly this text that was recorded after message index `after`.

    appended: the text was added to what the message box already held, so the recorded message
    ends with it instead of being equal to it.
    """
    want = get_backend().normalize_newlines(text).strip()
    for m in _conv(rec).messages:
        if m["index"] <= after or m["role"] != "user":
            continue
        got = _typed_text(m["text"])
        if get_backend().normalize_newlines(m["text"]).strip() == want or got == want or (appended and got.endswith(want)):
            return m
    return None


def _queue_texts(rec: dict) -> list[str]:
    """Text of every message waiting in the session's queue."""
    out = []
    for q in (_conv(rec).queue().get("waiting") or []):
        c = q.get("content")
        if isinstance(c, list):
            c = "\n".join(b.get("text", "") for b in c if isinstance(b, dict))
        out.append(get_backend().normalize_newlines(str(c or "")).strip())
    return out


def _queued(rec: dict, text: str, queue_before: list[str]) -> bool:
    """True only when a NEW queue entry holds exactly this text (not a substring, not an older entry)."""
    want = get_backend().normalize_newlines(text).strip()
    now = _queue_texts(rec)
    return bool(want) and now.count(want) > queue_before.count(want)


def _turn_reply(rec: dict, prompt_index: int):
    """(finished, reply) for the turn that starts at prompt_index. Finished with no reply means
    the turn was closed by the next user message before Claude wrote any text.

    The turn is the run of messages after the prompt up to the next user message, so a later
    turn's reply is never returned for this prompt.
    """
    conv = _conv(rec)
    turn, closed = [], False
    for m in conv.messages:
        if m["index"] <= prompt_index:
            continue
        if m["role"] == "user":
            closed = True
            break
        turn.append(m)
    texts = [m for m in turn if m["role"] == "assistant" and m["text"]]
    reply = texts[-1] if texts else None
    if closed:
        return True, reply
    proc = store.live_processes().get(rec["sessionId"])
    busy = bool(proc and proc.get("status") == "busy")
    last = turn[-1] if turn else None
    done = bool(reply and last is reply and not conv.pending_tool_calls() and not busy)
    return done, reply


def _misdelivery(rec: dict, text: str, after: int) -> dict:
    """What was recorded instead of the prompt, and whether another session received it."""
    recorded = [m["text"][:200] for m in _conv(rec).messages if m["index"] > after and m["role"] == "user"]
    elsewhere = []
    want = text.strip()
    for other in store.load_records():
        if other["sessionId"] == rec["sessionId"]:
            continue
        paths = store.session_transcripts(other)
        try:
            if not paths or time.time() - paths[-1].stat().st_mtime > 120:
                continue
            users = [m for m in _conv(other).messages if m["role"] == "user"]
        except OSError:
            continue
        if users and users[-1]["text"].strip() == want:
            elsewhere.append(other["sessionId"])
    return {"recorded_instead": recorded, "found_in_other_sessions": elsewhere}


@cmd(chat, "send", session=True, tag=UI_TAG)
@click.argument("text")
@click.option("--wait", "wait_s", default=0.0, help="Then wait up to this many seconds for the reply (exit 5 on timeout).")
@click.option("--verify-timeout", default=20.0, show_default=True,
              help="Seconds to wait for the exact prompt to appear in the session's transcript.")
@click.option("--no-verify", is_flag=True, help="Do not check that the prompt was recorded.")
@click.option("--append", is_flag=True, help="Send even when the message box already holds text (it is sent together).")
def chat_send(text, wait_s, verify_timeout, no_verify, append):
    """Send a prompt to a session, then confirm the exact text was recorded there.

    Fails with 'prompt_not_delivered' when the transcript does not show the exact prompt.
    If Claude is busy the app queues the prompt.
    """
    if not text.strip():
        raise CliError("empty_prompt", "The prompt is empty.")
    if no_verify and wait_s:  # checked before anything is sent, and in --dry-run too
        raise CliError("usage_error", "--wait needs verification; remove --no-verify. Nothing was sent.", exit_code=2)
    rec = _rec()
    before = len(_conv(rec).messages)
    queue_before = _queue_texts(rec)
    result = _ui("chat send", _send_steps(text, append=append))
    if not result["executed"] or no_verify:
        return result
    prompt = store.wait_for(lambda: _find_prompt(rec, text, before, append), verify_timeout, 1.0)
    if prompt is None:
        if _queued(rec, text, queue_before):
            result.update(verified=True, delivered="queued",
                          note="Claude is busy; the app queued the prompt. It is not in the conversation yet.")
            if wait_s:
                prompt = store.wait_for(lambda: _find_prompt(rec, text, before), wait_s, 1.5)
            if prompt is None:
                if wait_s:
                    raise CliError("timeout", f"The queued prompt did not start within {wait_s:g} seconds.",
                                   exit_code=5, details={"delivered": "queued"})
                return result
        else:
            detail = _misdelivery(rec, text, before)
            raise CliError(
                "prompt_not_delivered",
                f"Input was sent, but the exact prompt did not appear in session {rec['sessionId']} "
                f"within {verify_timeout:g} seconds. Do not retry before looking at the app.",
                hint="The keys may have gone to another field (for example the Browser address bar or the "
                     "Terminal pane) or another session. See error.details for what was recorded.",
                details=detail)
    result.update(verified=True, delivered="recorded", prompt_index=prompt["index"],
                  note="The exact prompt is in the session's transcript.")
    if append and _typed_text(prompt["text"]) != get_backend().normalize_newlines(text).strip():
        result.update(sent_text=_typed_text(prompt["text"]),
                      note="The message box already held text: it was sent together with the prompt (see sent_text).")
    if wait_s:
        def replied():
            done, reply = _turn_reply(rec, prompt["index"])
            return (reply or "no_reply") if done else None
        got = store.wait_for(replied, wait_s, 1.5)
        if got is None:
            raise CliError("timeout", f"The prompt was delivered, but no finished reply came within {wait_s:g} seconds.",
                           hint="Check 'sessions status'; the session may be waiting for an approval.",
                           exit_code=5, details={"delivered": True, "prompt_index": prompt["index"]})
        if not isinstance(got, dict):
            raise CliError("no_reply",
                           "The prompt was delivered, but its turn ended without a reply from Claude: "
                           "the next user message started before any answer was written (stopped or superseded).",
                           hint="Read the conversation with 'chat read' before sending again.",
                           details={"delivered": True, "prompt_index": prompt["index"]})
        result["reply"] = transcript.public_message(got)
    return result


@cmd(chat, "queue-add", session=True, tag=UI_TAG)
@click.argument("text")
@click.option("--verify-timeout", default=15.0, show_default=True,
              help="Seconds to wait for the message to appear in the queue or the conversation.")
def chat_queue_add(text, verify_timeout):
    """Queue a message while Claude is working (the app's queue key), then confirm it was queued.

    'verified' is true when the exact text shows up as a new queue entry or in the conversation, and
    null ('delivered': 'unknown') when the files do not show it: the app can hold a queued message
    without writing it down, so do not send it again before looking at the app.
    """
    if not text.strip():
        raise CliError("empty_prompt", "The message is empty.")
    rec = _rec()
    before = len(_conv(rec).messages)
    queue_before = _queue_texts(rec)
    result = _ui("chat queue-add", _send_steps(text, send="queue"))
    if not result["executed"]:
        return result

    def landed():
        if _queued(rec, text, queue_before):
            return "queued"
        return "recorded" if _find_prompt(rec, text, before) else None
    where = store.wait_for(landed, verify_timeout, 1.0)
    if where is None:
        # The app can hold a queued message in memory without writing it to the transcript (seen live
        # during a compaction), so "not found" is unknown, not "not delivered".
        result.update(verified=None, delivered="unknown", recorded_instead=_misdelivery(rec, text, before)["recorded_instead"],
                      note=f"Input was sent, but after {verify_timeout:g} seconds the message is in neither the transcript's "
                           "queue nor the conversation. The app may still be holding it in its queue: do NOT send it "
                           "again before looking at the app, or it may run twice.")
        return result
    result.update(verified=True, delivered=where,
                  note="The message is waiting in the queue." if where == "queued"
                  else "Claude was not busy any more: the message went straight into the conversation.")
    return result


@cmd(chat, "slash", session=True, tag=UI_TAG)
@click.argument("command")
@click.argument("args", nargs=-1)
def chat_slash(command, args):
    """Run a slash command, for example: chat slash compact, chat slash code-review.

    'verified' is true only when the transcript recorded this command; 'transcript_activity' alone is not proof.
    """
    text = "/" + command.lstrip("/") + (" " + " ".join(args) if args else "")
    rec = _rec()
    marks = _transcript_marks(rec)
    return _confirm_command(rec, _ui("chat slash", _send_steps(text, repeat_send=True)), marks, command.lstrip("/"))


@cmd(chat, "mention", session=True, tag=UI_TAG)
@click.argument("path")
@click.argument("text", default="")
def chat_mention(path, text):
    """Send a prompt that @-mentions a file."""
    return _ui("chat mention", _send_steps(f"@{path} {text}".strip()))


@cmd(chat, "compact", session=True, tag=UI_TAG)
def chat_compact():
    """Compact the session (sends /compact)."""
    rec = _rec()
    marks = _transcript_marks(rec)
    return _confirm_command(rec, _ui("chat compact", _send_steps("/compact", repeat_send=True)), marks, "compact", 20.0)


@cmd(chat, "composer", session=True, tag=UI_TAG)
@click.option("--no-focus", is_flag=True, help="Send no key at all: read whatever field has focus right now.")
def chat_composer(no_focus):
    """Read what is typed in the message box (not sent yet).

    'text' is null when the OS cannot read the field (only macOS can today). With --no-focus nothing is
    pressed and no session is opened: the message box of the session on screen is read from the window.
    """
    if no_focus:
        b = get_backend()
        if _state["dry_run"]:
            return {"action": "chat composer", "dry_run": True, "executed": False, "steps": [{"do": "read_window"}]}
        boxes = dialogs.message_boxes(b.window_nodes())
        how = "window"
        if not boxes:  # no readable window, or no message box in it: fall back to the focused field
            ctx = b.focused_context()
            ours = bool(ctx.get("page_urls")) and not ui._foreign_page(ctx) and ctx.get("role") == "AXTextArea"
            boxes = [ctx["value"]] if ours and isinstance(ctx.get("value"), str) else []
            how = "focused_field"
        text = boxes[0] if boxes else None
        return {"action": "chat composer", "executed": True, "dry_run": False, "method": "read-only", "read_from": how,
                "text": text, "readable": text is not None, "empty": (not text.strip()) if text is not None else None,
                "message_boxes": len(boxes), "all_texts": boxes if len(boxes) > 1 else None,
                "note": "This is the message box of the session the app shows now; no key was pressed." if text is not None
                else "No message box could be read: the app is not running, not showing a session, or this OS "
                     "(or a missing input permission) does not allow reading the window."}
    out = _ui("chat composer", [ui.shortcut("focus-prompt"), ("wait", 0.3), ("text_focus",), ("read_focus",)])
    return _composer_result(out)


def _composer_result(out: dict) -> dict:
    if out.get("executed"):
        text = out.pop("composer", None)
        out.update(text=text, readable=text is not None, empty=(not text.strip()) if text is not None else None,
                   verified=text is not None,
                   note="This is the text in the message box." if text is not None else
                   "The message box got focus, but this OS does not let its text be read.")
    return out


@cmd(chat, "clear-composer", session=True, tag=UI_TAG)
def chat_clear_composer():
    """Empty the message box (select all, delete), for example after a send that stopped half way.

    Only unsent text is removed; nothing in the conversation changes. 'verified' is true when the box
    reads empty afterwards, null when the OS cannot read it.
    """
    steps = [ui.shortcut("focus-prompt"), ("wait", 0.3), ("text_focus",)]
    out = _ui("chat clear-composer", steps + [ui.shortcut("select-all"), ui.shortcut("delete-selection"),
                                              ("wait", 0.3), ("text_focus",), ("read_focus",)])
    if out.get("executed"):
        after = out.pop("composer", None)
        out.update(text_after=after, cleared=(not after.strip()) if after is not None else None,
                   verified=(not after.strip()) if after is not None else None,
                   note="The message box is empty." if after is not None and not after.strip() else
                   ("The message box still holds text: look at the app." if after else
                    "Select-all and delete were sent, but this OS does not let the message box be read."))
    return out


_simple_ui(chat, "stop", "stop", "Stop / interrupt Claude's response.")
_simple_ui(chat, "view-mode", "cycle-view-mode", "Cycle the transcript view (Normal, Thinking, Verbose).")
_simple_ui(chat, "accept-suggestion", "accept-suggestion", "Accept the suggested prompt in an empty prompt box.")


def _menu_cmd(name, shortcut_name, doc):
    @cmd(chat, name, session=True, tag=UI_TAG, help=doc)
    @click.option("--item", type=click.IntRange(1, 9), help="Menu item number to pick (as shown in the open menu).")
    def _f(item):
        steps = [ui.shortcut(shortcut_name)]
        if item:
            steps += [("wait", 0.3), ui.shortcut(f"menu-item-{item}")]
        return _ui(f"chat {name}", steps)
    return _f


_menu_cmd("model", "model-menu", "Open the model menu; --item N picks an entry.")
_menu_cmd("effort", "effort-menu", "Open the effort (thinking) menu; --item N picks an entry.")


@cmd(chat, "permission-mode", session=True, tag=UI_TAG)
@click.option("--item", type=int, default=None, help="Refused: choosing the mode is left to a person.")
def chat_permission_mode(item):
    """Show the current permission mode and open the mode menu. Picking an entry is left to you."""
    rec = _rec()
    if item is not None:
        raise human_only("chat permission-mode --item", "open the permission mode menu and choose Manual, Accept edits, Plan, Auto or Bypass permissions yourself.")
    out = _ui("chat permission-mode", [ui.shortcut("permission-menu")])
    out["current_mode"] = rec.get("permissionMode")
    return out


@cmd(chat, "plan-mode", session=True, tag=UI_TAG)
def chat_plan_mode():
    """Open the permission mode menu so you can choose Plan."""
    out = _ui("chat plan-mode", [ui.shortcut("permission-menu")])
    out["current_mode"] = _rec().get("permissionMode")
    return out


MSG_MENU = "it is a hover action on a message, with no shortcut, link or file route"
_na(chat, "attach", "attaching to an existing session uses the + menu's native file dialog or drag and drop",
    "click + > Add files or photos, or drop the file on the prompt box. For a NEW session, 'sessions new --folder <dir> --file <path>' "
    "attaches the file through the app's own link; in an existing session 'chat mention <path>' refers to a file in the folder.",
    "Attach a file or image.", args=("path",))
_na(chat, "retry", MSG_MENU, "hover the reply and choose Retry.", "Retry a response.", args=("message",))
_na(chat, "edit", MSG_MENU, "hover your message and choose Edit message.", "Edit a sent message.", args=("message",))
_na(chat, "rewind", MSG_MENU, "hover your message and choose Rewind to here. 'chat checkpoints' lists what can be restored.", "Rewind the session to an earlier message.", args=("message",))
_na(chat, "fork-from", MSG_MENU, "hover the message and choose Fork from here.", "Fork the session from a message.", args=("message",))
_na(chat, "feedback", MSG_MENU, "use the thumbs up / down under the reply.", "Rate a response.", args=("rating",))
_na(chat, "queue-remove", "queued-message actions are hover controls on the queued row", "hover the queued message and choose Remove.", "Discard a queued message.")


# ------------------------------------------------------------------ side chat
_simple_ui(side_chat, "open", "side-chat", "Open a side chat on a session.")
_simple_ui(side_chat, "close", "close-pane", "Close the focused side chat pane.")


@cmd(side_chat, "ask", session=True, tag=UI_TAG)
@click.argument("text")
def side_chat_ask(text):
    """Open a side chat and ask a question. The answer is not added to the main thread."""
    return _ui("side-chat ask", [ui.shortcut("side-chat"), ("wait", 0.8)] + _send_steps(text, focus=False))


@cmd(side_chat, "list", session=True)
def side_chat_list():
    """Side chats and other sessions started from this one, with how they relate to it."""
    rec = _rec()
    sid = rec["sessionId"]
    rows = []
    for r in store.load_records():
        sp = r.get("spawnedFrom")
        parent = sp.get("sessionId") if isinstance(sp, dict) else sp
        if parent == sid or r.get("forkedFromSessionId") == sid:
            rows.append({"id": r["sessionId"], "title": r.get("title"),
                         "relation": "fork" if r.get("forkedFromSessionId") == sid else (sp.get("kind") if isinstance(sp, dict) and sp.get("kind") else "started-from"),
                         "last_activity_at": store.iso(r.get("lastActivityAt"))})
    side_records = [r for r in transcript.read_records(store.session_transcripts(rec)) if r.get("isSidechain")]
    return {"session": sid, "related_sessions": rows, "sidechain_records_in_transcript": len(side_records),
            "relation_note": "A side chat sees the main conversation but its answers are not added to the main thread."}


# ------------------------------------------------------------------ approvals
WAITING_STATES = ("waiting", "blocked", "needs_input", "awaiting_input", "awaiting_approval")


def _pending(rec: dict) -> list[dict]:
    conv = _conv(rec)
    proc = store.live_processes().get(rec["sessionId"])
    live = bool(proc) and not rec.get("isArchived")
    out = []
    for c in conv.pending_tool_calls():
        d = transcript.public_tool(c, full=True)
        d["session"] = rec["sessionId"]
        d["waiting_seconds"] = round(time.time() - store.session_transcripts(rec)[-1].stat().st_mtime, 1)
        d["process_status"] = proc.get("status") if proc else None
        status = d["process_status"]
        if not live:
            d["state"] = "unresolved_session_not_live"  # abandoned or interrupted; nobody can approve it now
        elif status in WAITING_STATES:
            d["state"] = "awaiting_approval"            # the session process itself says it is waiting
        elif status == "busy":
            d["state"] = "awaiting_approval" if store.waiting_on_tool(rec) else "running_or_unknown"
        else:
            d["state"] = "unresolved_session_idle"      # process is idle: the call was abandoned, not pending
        out.append(d)
    return out


@cmd(approvals, "list", session=True)
@click.option("--min-wait", default=5.0, show_default=True, help="Ignore tool calls younger than this many seconds.")
def approvals_list(min_wait):
    """Tool calls that have no result yet in live sessions - the ones likely waiting on you.

    Calls without a result in a session that is archived, not running or idle are listed under
    'unresolved', not 'pending': no approval is possible there.
    """
    live = store.live_processes()
    one = _state["session"]  # without -s: every live session
    if one:
        recs = [store.find_record(one)]
    else:
        recs = [r for r in store.load_records() if r["sessionId"] in live and not r.get("isArchived")]
    found = [p for r in recs for p in _pending(r)]
    rows = [p for p in found if not p["state"].startswith("unresolved") and p["waiting_seconds"] >= min_wait]
    unresolved = [p for p in found if p["state"].startswith("unresolved")]
    return {"count": len(rows), "pending": rows, "unresolved": unresolved,
            "note": "state 'awaiting_approval' means the session process reports it is waiting, or it is in a manual "
                    "permission mode and has been idle on the call; 'running_or_unknown' may simply be running."}, \
        _human([{k: p[k] for k in ("session", "index", "name", "summary", "state", "waiting_seconds")} for p in rows])


@cmd(approvals, "show", session=True, numeric=True)
@click.argument("ref", default="-1")
def approvals_show(ref):
    """Tool-call details for an approval request (input, result, decision)."""
    return transcript.public_tool(_conv().tool_call(ref), full=True)


@cmd(approvals, "history", session=True)
@click.option("--limit", default=50, show_default=True)
def approvals_history(limit):
    """Past permission decisions recorded on tool results.

    'source' is the app's raw value. It does not reliably tell "allowed once" from "always allow":
    a review saw 'user_permanent' recorded for a request the user had allowed once.
    """
    rows = [{"index": c["index"], "name": c["name"], "summary": transcript.tool_summary(c),
             "decision": (c["decision"] or {}).get("decision"), "source": (c["decision"] or {}).get("source"),
             "reason": (c["decision"] or {}).get("reasonType") or (c["decision"] or {}).get("grantScope"), "at": c["result_at"]}
            for c in _conv().tool_calls if c["decision"]]
    return {"count": len(rows), "decisions": rows[-limit:]}, _human(rows[-limit:])


def _human_cmd(group, name, manual, doc):
    def _f(**_kw):
        raise human_only(f"{group.name} {name}", manual)
    _f.__doc__ = doc
    _f = click.argument("ref", required=False)(_f)
    return cmd(group, name, session=True, tag=HUMAN_TAG)(_f)


_human_cmd(approvals, "approve", "review the request card in the session and click Allow once.", "Approve a tool request.")
_human_cmd(approvals, "always-allow", "review the request card and choose Allow for this session or Always allow.", "Always allow a tool.")
_na(approvals, "deny", "the Deny button is on the request card, which has no shortcut", "click Deny on the request card (or press the Stop shortcut with 'chat stop' to interrupt the turn).", "Deny a tool request.", args=("ref",))


# -------------------------------------------------------------------- changes
@cmd(changes, "files", session=True)
@click.option("--scope", default="all", show_default=True, help="all | uncommitted | <commit sha>")
@click.option("--base", default=None, help="Base branch for scope 'all' (default: the session's base branch, else main).")
@click.option("--dir", "subdir", default=None, help="Repository subfolder inside the session folder.")
def changes_files(scope, base, subdir):
    """Changed files with added / removed line counts."""
    rec = _rec()
    repo = _repo(rec, subdir)
    rows = gitops.changed_files(repo, scope, base or rec.get("sourceBranch"))
    return {"scope": scope, "repository": repo, "count": len(rows), "added": sum(r["added"] for r in rows),
            "removed": sum(r["removed"] for r in rows), "files": rows}, _human(rows) if rows else "No changes"


@cmd(changes, "diff", session=True)
@click.option("--scope", default="all", show_default=True, help="all | uncommitted | <commit sha>")
@click.option("--path", default=None, help="Only this file.")
@click.option("--context", default=3, show_default=True)
@click.option("--base", default=None, help="Base branch for scope 'all' (default: the session's base branch, else main).")
@click.option("--dir", "subdir", default=None, help="Repository subfolder inside the session folder.")
def changes_diff(scope, path, context, base, subdir):
    """The diff the Changes pane shows."""
    rec = _rec()
    repo = _repo(rec, subdir)
    text = gitops.diff(repo, scope, path, context, base or rec.get("sourceBranch"))
    return {"scope": scope, "repository": repo, "path": path, "empty": not text.strip(), "diff": text}, text or "No changes"


@cmd(changes, "discard", session=True)
@click.argument("paths", nargs=-1, required=True)
@click.option("--yes", is_flag=True, help="Confirm: uncommitted edits to these files are lost.")
def changes_discard(paths, yes):
    """Discard uncommitted changes to tracked files (revert)."""
    _cwd()
    _confirm(yes, f"Discarding uncommitted changes to {len(paths)} file(s)")
    cwd = _repo()
    done = gitops.discard(cwd, list(paths))
    return {"discarded": done, "skipped_untracked": [p for p in paths if p not in done]}


_human_cmd(changes, "accept", "in Manual mode, review the proposed edit in the session and click Accept.", "Accept a proposed edit.")
_simple_ui(changes, "pane", "toggle-diff", "Toggle the Changes (diff) pane.")
_na(changes, "comment", "line comments are added by hovering a diff line and clicking +", "open the Changes pane, hover the line, click +, type the comment; submit all with the Submit shortcut.", "Comment on a diff line.", args=("path", "line", "text"))


# ---------------------------------------------------------------------- files
@cmd(files, "tree", session=True)
@click.option("--depth", default=2, show_default=True)
@click.option("--hidden", is_flag=True, help="Include dot-files.")
def files_tree(depth, hidden):
    """File tree of the session folder (Files pane)."""
    cwd = _cwd()
    rows = project.file_tree(cwd, depth=depth, show_hidden=hidden)
    return {"root": cwd, "count": len(rows), "entries": rows}, "\n".join("  " * (r["depth"] - 1) + Path(r["path"]).name + ("/" if r["type"] == "dir" else "") for r in rows)


@cmd(files, "read", session=True)
@click.argument("path")
@click.option("--max-bytes", default=200000, show_default=True)
def files_read(path, max_bytes):
    """Read a file from the session folder."""
    p = project.resolve_in(_cwd(), path)
    if p.is_dir():
        raise CliError("is_a_folder", f"{path} is a folder.", hint="Use 'files tree'.")
    raw = p.read_bytes()[:max_bytes]
    text = get_backend().normalize_newlines(raw.decode("utf-8", errors="replace"))
    return {"path": str(p), "size": p.stat().st_size, "truncated": p.stat().st_size > max_bytes, "content": text}, text


@cmd(files, "open", session=True, tag="[opens an editor]")
@click.argument("path")
@click.option("--editor", default=None, help="code | cursor | zed (default: first one found, else the OS default app).")
@click.option("--line", type=int, default=None)
def files_open(path, editor, line):
    """Open a file in an editor (Open in)."""
    p = project.resolve_in(_cwd(), path)
    if _state["dry_run"]:
        return {"path": str(p), "opened_with": None, "dry_run": True}
    return {"path": str(p), "opened_with": get_backend().open_in_editor(p, editor, line), "dry_run": False}


@cmd(files, "reveal", session=True, tag="[opens the file manager]")
@click.argument("path", default=".")
def files_reveal(path):
    """Show a file in Finder / Explorer / the file manager."""
    p = project.resolve_in(_cwd(), path)
    if not _state["dry_run"]:
        get_backend().reveal_path(p)
    return {"path": str(p), "revealed": not _state["dry_run"], "dry_run": _state["dry_run"]}


@cmd(files, "copy-path", session=True)
@click.argument("path")
@click.option("--kind", type=click.Choice(["absolute", "relative", "filename"]), default="absolute", show_default=True)
def files_copy_path(path, kind):
    """Copy a file's absolute path, relative path or filename."""
    cwd = _cwd()
    p = project.resolve_in(cwd, path)
    text = {"absolute": str(p), "relative": p.relative_to(Path(cwd).resolve()).as_posix(), "filename": p.name}[kind]
    return _copy(text, f"{kind} path")


_na(files, "edit", "the Files pane editor is an in-app text editor", "open the file in the Files pane, or edit it with your own editor ('files open').", "Edit a file in the Files pane.", args=("path",))


# ------------------------------------------------------------------- terminal
@cmd(terminal, "commands", session=True)
@click.option("--limit", default=0, help="Only the last N commands.")
@click.option("--output/--no-output", "with_output", default=False, help="Include each command's output.")
def terminal_commands(limit, with_output):
    """Shell commands the session ran."""
    rows = _conv().commands()
    rows = rows[-limit:] if limit else rows
    if not with_output:
        rows = [{k: v for k, v in r.items() if k != "output"} for r in rows]
    return {"count": len(rows), "commands": rows}, _human([{k: r[k] for k in ("index", "command", "done", "is_error")} for r in rows])


@cmd(terminal, "output", session=True, numeric=True)
@click.argument("index", type=int, default=-1)
def terminal_output(index):
    """Output of one command (INDEX from 'terminal commands'; -1 is the last)."""
    rows = _conv().commands()
    if not rows:
        raise CliError("no_commands", "This session has not run any shell command.")
    i = index - 1 if index > 0 else len(rows) + index
    if index == 0 or not 0 <= i < len(rows):
        raise CliError("command_not_found", f"Command {index} is out of range (1..{len(rows)}).")
    return rows[i], rows[i]["output"] or "(no output yet)"


_simple_ui(terminal, "pane", "toggle-terminal", "Toggle the terminal pane.")
_na(terminal, "new-tab", "the + button above the terminal has no shortcut", "click + above the terminal.", "Open a new terminal tab.")
_na(terminal, "clear", "Clear terminal is in the terminal's own menu", "use the terminal menu's Clear terminal.", "Clear the terminal.")


# -------------------------------------------------------------------- browser
@cmd(browser, "history", session=True)
@click.option("--urls", is_flag=True, help="Only steps that navigated to a URL.")
def browser_history(urls):
    """Pages and actions the session performed in the Browser pane."""
    rows = [r for r in _conv().browser() if not urls or r["url"]]
    return {"count": len(rows), "actions": rows}, _human(rows)


@cmd(browser, "console")
@click.option("-n", "--lines", default=40, show_default=True)
@click.option("--level", default="", help="info | warn | error")
def browser_console(lines, level):
    """Console output of the in-app browser (from in-app-browser.log)."""
    path = get_backend().logs_dir() / "in-app-browser.log"
    if not path.is_file():
        raise CliError("log_not_found", f"No browser log at {path}.", hint="Open a page in the Browser pane first.")
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        rows = [ln.rstrip("\r\n") for ln in fh if not level or f"[{level.lower()}]" in ln.lower()][-lines:]
    return {"file": str(path), "lines": rows}, "\n".join(rows)


def _tool_results(name_part: str) -> list[dict]:
    return [{"tool_index": c["index"], "at": c["at"], "input": c["input"], "result": c["result"]}
            for c in _conv().tool_calls if name_part in c["name"]]


@cmd(browser, "network", session=True)
def browser_network():
    """Network requests the session read from the Browser pane."""
    rows = _tool_results("read_network_requests")
    return {"count": len(rows), "reads": rows}


@cmd(browser, "screenshots", session=True)
def browser_screenshots():
    """Screenshots the Browser pane saved for this session."""
    out = []
    for p in store.session_transcripts(_rec()):
        d = p.with_suffix("") / "tool-results"
        if d.is_dir():
            out += [{"path": str(f), "size": f.stat().st_size} for f in sorted(d.iterdir())
                    if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
    return {"count": len(out), "screenshots": out}, _human(out)


@cmd(browser, "dev-servers", session=True)
def browser_dev_servers():
    """Dev servers configured for the project (.claude/launch.json)."""
    rows = project.read_launch(Path(_cwd()))
    return {"count": len(rows), "configurations": rows}


_simple_ui(browser, "pane", "toggle-browser", "Toggle the Browser pane.")
_simple_ui(browser, "select-element", "select-element", "Start element selection in the Browser pane.")
ADDR = "the Browser pane's toolbar (address bar, reload, back, forward) has no shortcut, and the pane is driven by the session itself"
_na(browser, "navigate", ADDR, "type the URL in the Browser pane's address bar, or ask the session: chat send \"open <url> in the browser pane\".", "Navigate the Browser pane to a URL.", args=("url",))
_na(browser, "reload", ADDR, "click Reload in the Browser pane.", "Reload the page.")
_na(browser, "screenshot", ADDR, "ask the session to take a screenshot; saved ones are listed by 'browser screenshots'. "
    "For a picture of the whole app window use 'window screenshot'.", "Capture a screenshot of the page in the Browser pane.")


# ------------------------------------------------------------------------ git
@cmd(git, "status", session=True)
def git_status():
    """Branch, ahead / behind and changed files."""
    return gitops.status(_repo())


@cmd(git, "branches", session=True)
def git_branches():
    """Current branch and local branches."""
    return gitops.branches(_repo())


@cmd(git, "log", session=True)
@click.option("-n", "--limit", default=10, show_default=True)
def git_log(limit):
    """Recent commits."""
    rows = gitops.log(_repo(), limit)
    return {"count": len(rows), "commits": rows}, _human([{"sha": r["sha"][:8], "date": r["date"], "subject": r["subject"]} for r in rows])


@cmd(git, "worktrees", session=True)
def git_worktrees():
    """Git worktrees of the session's repository."""
    rows = gitops.worktrees(_repo())
    return {"count": len(rows), "worktrees": rows}, _human(rows)


@cmd(git, "commit", session=True)
@click.option("-m", "--message", required=True)
@click.option("--all", "add_all", is_flag=True, help="Stage all changes first.")
def git_commit(message, add_all):
    """Commit changes in the session folder."""
    return gitops.commit(_repo(), message, add_all)


@cmd(git, "push", session=True)
@click.option("--remote", default="origin", show_default=True)
@click.option("--yes", is_flag=True, help="Confirm: this publishes commits to the remote.")
def git_push(remote, yes):
    """Push the current branch."""
    _cwd()
    _confirm(yes, "Pushing to a remote")
    cwd = _repo()
    return gitops.push(cwd, remote)


@cmd(git, "pr-create", session=True)
@click.option("--title", required=True)
@click.option("--body", default="")
@click.option("--draft", is_flag=True)
@click.option("--yes", is_flag=True, help="Confirm: this creates a public pull request.")
def git_pr_create(title, body, draft, yes):
    """Create a pull request with the GitHub CLI."""
    _cwd()
    _confirm(yes, "Creating a pull request")
    cwd = _repo()
    args = ["pr", "create", "--title", title, "--body", body] + (["--draft"] if draft else [])
    return {"url": gitops.gh(cwd, *args).strip().splitlines()[-1]}


@cmd(git, "pr-status", session=True)
def git_pr_status():
    """Pull request and CI status for the current branch."""
    out = gitops.gh(_repo(), "pr", "view", "--json", "number,title,state,url,isDraft,statusCheckRollup,mergeable")
    return json.loads(out)


_na(git, "pr-auto-fix", "Auto-fix and Merge when ready are in the PR's menu in the Changes card", "open the Changes card, open the menu beside the PR title and choose Auto-fix or Merge when ready.", "Turn PR auto-fix or auto-merge on.")


# ---------------------------------------------------------------------- tasks
@cmd(tasks, "todos", session=True)
def tasks_todos():
    """The task list shown under the latest message."""
    t = _conv().todos()
    return t, "\n".join(f"[{'x' if i['status'] == 'completed' else ('>' if i['status'] == 'in_progress' else ' ')}] {i['content']}" for i in t["items"]) or "(no task list)"


@cmd(tasks, "background", session=True)
def tasks_background():
    """Background tasks: subagents, background commands, workflows."""
    rows = _conv().background()
    return {"count": len(rows), "running": sum(1 for r in rows if not r["done"]), "tasks": rows}, _human(rows)


@cmd(tasks, "subagents", session=True)
def tasks_subagents():
    """Subagent transcripts stored for the session."""
    out = []
    for p in store.session_transcripts(_rec()):
        d = p.with_suffix("") / "subagents"
        if d.is_dir():
            for f in sorted(d.glob("*.jsonl")):
                conv = transcript.Conversation([dict(r, isSidechain=False) for r in transcript.read_records([f])])
                out.append({"file": str(f), "messages": len(conv.messages), "tool_calls": len(conv.tool_calls),
                            "last_text": (conv.messages[-1]["text"][:200] if conv.messages else "")})
    return {"count": len(out), "subagents": out}, _human(out)


@cmd(tasks, "plan", session=True)
def tasks_plan():
    """The plan shown in the Plan pane."""
    p = _conv().plan()
    if not p:
        return {"plan": None, "accepted": False}, "No plan yet"
    return p, p["plan"]


@cmd(tasks, "scheduled")
def tasks_scheduled():
    """Scheduled tasks (routines) saved by the app."""
    rows = store.scheduled_tasks()
    return {"count": len(rows), "scheduled_tasks": rows}


_na(tasks, "stop", "stopping a background task is a button in the Background tasks pane", "open Background tasks, click the entry and stop it.", "Stop a background task.", args=("ref",))


# ----------------------------------------------------------------- connectors
@cmd(connectors, "list", session=True)
def connectors_list():
    """MCP servers / connectors configured for a session, and which ones it actually called."""
    rec = _rec()
    used: dict[str, int] = {}
    for c in _conv(rec).tool_calls:
        if c["name"].startswith("mcp__"):
            server = c["name"].split("__")[1]
            used[server] = used.get(server, 0) + 1
    rows = [{"name": s.get("name"), "url": s.get("url"), "tools": len(s.get("tools") or []), "source": "claude.ai connector"}
            for s in rec.get("remoteMcpServersConfig") or []]
    return {"configured": rows, "servers_called": used}


@cmd(connectors, "log")
@click.option("-n", "--lines", default=40, show_default=True)
def connectors_log(lines):
    """Tail of the MCP log."""
    path = get_backend().logs_dir() / "mcp.log"
    if not path.is_file():
        raise CliError("log_not_found", f"No MCP log at {path}.")
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        rows = [ln.rstrip("\r\n") for ln in fh][-lines:]
    return {"file": str(path), "lines": rows}, "\n".join(rows) or "(empty)"


# -------------------------------------------------------------- notifications
@cmd(notifications, "list")
def notifications_list():
    """Sessions that want attention: waiting for input or approval, or failed."""
    rows = [{"id": r["id"], "title": r["title"], "status": r["status"], "summary": r["summary"], "needs_action": r["needs_action"],
             "last_activity_at": r["last_activity_at"]}
            for r in store.list_sessions() if r["status"] in ("needs_input", "failed")]
    return {"count": len(rows), "notifications": rows, "waiting_markers": store.waiting_markers()}, _human(rows)


# ------------------------------------------------------------------ shortcuts
@cmd(shortcuts_g, "list")
@click.option("--area", default="", help="sessions | chat | changes | browser | terminal | window | side-chat | menus | app")
def shortcuts_list(area):
    """Code-mode keyboard shortcuts for this OS."""
    rows = [r for r in shortcuts.table() if not area or r["area"] == area]
    return {"os": get_backend().name, "count": len(rows), "shortcuts": rows}, _human([{k: r[k] for k in ("name", "this_os", "description")} for r in rows])


@cmd(shortcuts_g, "set")
@click.argument("name")
@click.argument("combo")
def shortcuts_set(name, combo):
    """Use another key for a named shortcut, for when an app update moved it (stored by the CLI only).

    COMBO is in macOS notation and is translated per OS, for example: shortcuts set toggle-diff cmd+shift+g
    """
    from cli_anything.claude_desktop.core import overrides
    if name not in shortcuts.SHORTCUTS:
        raise CliError("unknown_shortcut", f"Unknown shortcut '{name}'.", hint="Run 'shortcuts list' for the names.")
    keys = [k.strip().lower() for k in combo.split("+")]
    if not combo.strip() or not all(keys):
        raise CliError("bad_combo", f"'{combo}' is not a key combination.", hint="Write it like cmd+shift+g or ctrl+`.", exit_code=2)
    overrides.set_shortcut(name, "+".join(keys))
    return {"name": name, "combo": "+".join(keys), "this_os": get_backend().translate_combo("+".join(keys)),
            "default": shortcuts.SHORTCUTS[name][0], "stored_in": str(overrides.path())}


@cmd(shortcuts_g, "reset")
@click.argument("name", required=False)
def shortcuts_reset(name):
    """Go back to the default key for one shortcut, or for all of them."""
    from cli_anything.claude_desktop.core import overrides
    data = overrides.load()
    removed = [name] if name and name in data["shortcuts"] else ([] if name else sorted(data["shortcuts"]))
    for n in removed:
        overrides.set_shortcut(n, None)
    return {"reset": removed, "still_overridden": sorted(overrides.load()["shortcuts"])}


@cmd(shortcuts_g, "press", tag=UI_TAG)
@click.argument("name")
def shortcuts_press(name):
    """Send a named shortcut to the app."""
    return _ui("shortcuts press", [ui.shortcut(name)], None)


@cmd(shortcuts_g, "show", tag=UI_TAG)
def shortcuts_show():
    """Open the app's own keyboard-shortcuts page (current app versions show it under Settings; nothing is changed)."""
    return _ui("shortcuts show", [ui.shortcut("show-shortcuts")], None)


_na(shortcuts_g, "menu", "menu-bar items are native menus (global bar on macOS, in-window on Windows and Linux) with no stable cross-platform route", "use the app's menu bar, or 'shortcuts press' for items that have a shortcut.", "Click a menu-bar item.", args=("path",))
_na(shortcuts_g, "palette", "the command palette / go-to-file box has no documented shortcut", "open it from the app and type.", "Open the command palette.")


# --------------------------------------------------------------------- window
@cmd(window, "state")
def window_state():
    """Window bounds, maximized / full-screen flags and pane layout (from app state files)."""
    return store.window_state()


@cmd(window, "screenshot", tag="[screen capture]")
@click.option("-o", "--output", default=None, type=click.Path(), help="PNG file to write (default: a new file in the system temp folder).")
@click.option("--overwrite", is_flag=True)
def window_screenshot(output, overwrite):
    """Save a picture of the Claude Desktop window, to show a person what is on screen.

    macOS captures only the app window (needs Screen Recording permission); Windows and Linux capture the screen.
    """
    import tempfile
    path = Path(output).expanduser() if output else Path(tempfile.gettempdir()) / f"claude-desktop-{int(time.time())}.png"
    if path.suffix.lower() != ".png":
        raise CliError("bad_output", "The screenshot is a PNG: give a file name ending in .png.", exit_code=2)
    if path.exists() and not overwrite:
        raise CliError("file_exists", f"{path} already exists.", hint="Pass --overwrite or another name.")
    if not path.parent.is_dir():
        raise CliError("folder_missing", f"Folder not found: {path.parent}")
    if _state["dry_run"]:
        return {"path": str(path), "captured": False, "dry_run": True}
    info = get_backend().screenshot_window(path)
    info.update(path=str(path.resolve()), size=path.stat().st_size, captured=True, dry_run=False)
    return info


@cmd(window, "dialogs", tag="[reads the window]")
def window_dialogs():
    """Dialogs and prompts the app window is showing: title, text, buttons, choices and the selected one.

    Covers what the session files do not record (workspace trust, model safeguard choice, native panels).
    Read-only: nothing is clicked. Permission choices stay with a person.
    """
    out = _window_dialogs()
    return out, (_human(out["dialogs"]) if out["dialogs"] else (out.get("detail") or "No dialog is showing"))


@cmd(window, "find", tag="[reads the window]")
@click.argument("text")
@click.option("--limit", default=50, show_default=True)
def window_find(text, limit):
    """Find text that is visible in the app window right now (labels, buttons, messages)."""
    b = get_backend()
    nodes = b.window_nodes()
    if nodes is None:
        raise CliError("window_not_readable", f"The app window cannot be read on {b.display_name} right now.",
                       hint=b.ui_permission_status().get("detail") or b.ui_permission_note)
    rows = dialogs.find_text(nodes, text, limit)
    return {"query": text, "count": len(rows), "matches": rows}, _human(rows)


_simple_ui(window, "close-pane", "close-pane", "Close the focused pane.", needs_session=False)
_simple_ui(window, "leave-split", "leave-split", "Take the focused session out of split view.", needs_session=False)
LAYOUT = "it needs a modifier-click, a drag or a title-bar button"
_na(window, "split", LAYOUT, "Option-click (Alt-click on Windows and Linux) a session, or right-click > Open in > Split view.", "Open a session in split view.")
_na(window, "pop-out", LAYOUT, "Cmd-click (Ctrl-click) a session, or right-click > Open in > New window.", "Open a session in its own window.")
_na(window, "side-panel", LAYOUT, "use the Show side panel / Hide side panel button in the title bar.", "Show or hide the side panel.")
_na(window, "resize-pane", LAYOUT, "drag the pane edge.", "Resize a pane.")
_na(window, "full-screen", "full screen is an OS window command that differs per OS and window manager", "use the OS full-screen control. 'window state' reports the current flag.", "Toggle full screen.")
_na(window, "simulator", "the iOS Simulator pane is macOS only and is driven by the session's own tools", "ask the session to run the app in the simulator.", "Open the iOS Simulator pane.")


# -------------------------------------------------------------------- project
@cmd(project_g, "info", session=True)
def project_info():
    """What the app finds in the session's folder (git, CLAUDE.md, dev servers, memory)."""
    return project.info(_cwd())


@cmd(project_g, "memory", session=True)
@click.argument("name", default="")
def project_memory(name):
    """Memory files for the session's project (Environment card > Memory)."""
    d = project.memory_dir(Path(_cwd()))
    if not name:
        return {"dir": str(d), "files": project.memory_files(Path(_cwd()))}
    p = d / Path(name).name
    if not p.is_file():
        raise CliError("file_missing", f"No memory file {name}.")
    text = p.read_text(encoding="utf-8", errors="replace")
    return {"file": str(p), "content": text}, text


@cmd(project_g, "instructions", session=True)
def project_instructions():
    """Project instructions (CLAUDE.md) for the session's folder."""
    p = Path(_cwd()) / "CLAUDE.md"
    if not p.is_file():
        return {"file": None, "content": ""}, "No CLAUDE.md in this folder"
    text = p.read_text(encoding="utf-8", errors="replace")
    return {"file": str(p), "content": text}, text


# ----------------------------------------------------------------------- repl
@cli.command(context_settings=CONTEXT)
@click.option("--json", "as_json", is_flag=True, help="JSON output for commands run inside the REPL.")
def repl(as_json):
    """Interactive mode (the default when no command is given)."""
    from cli_anything.claude_desktop.utils.repl_skin import ReplSkin
    skin = ReplSkin("claude_desktop", version=__version__)
    skin.print_banner()
    _state.update(repl=True, json=as_json or _state["json"])
    groups = {name: (c.help or "").split(".")[0] for name, c in cli.commands.items() if name != "repl"}
    try:
        pt = skin.create_prompt_session() if sys.stdin.isatty() else None
    except Exception:
        pt = None
    while True:
        try:
            cur = Session().current or ""
            line = skin.get_input(pt, project_name=cur[-8:], modified=False) if pt else input("claude-desktop> ")
        except (EOFError, KeyboardInterrupt):
            break
        line = line.strip()
        if not line:
            continue
        if line in ("exit", "quit", "q"):
            break
        if line in ("help", "?"):
            skin.help(groups)
            continue
        try:
            args = shlex.split(line, posix=get_backend().name != "windows")
        except ValueError as exc:
            skin.error(f"Could not parse the line: {exc}")
            continue
        try:
            cli.main(args=args, prog_name="cli-anything-claude-desktop", standalone_mode=False)
        except click.exceptions.Exit:
            pass
        except click.ClickException as exc:
            skin.error(exc.format_message())
        except SystemExit:
            pass
    _state["repl"] = False
    skin.print_goodbye()


def main() -> None:
    _utf8_stdio()
    try:
        cli.main(prog_name="cli-anything-claude-desktop", standalone_mode=False)
    except click.exceptions.Abort:
        sys.exit(130)
    except click.ClickException as exc:
        if "--json" in sys.argv:
            click.echo(json.dumps({"ok": False, "command": " ".join(a for a in sys.argv[1:3] if not a.startswith("-")),
                                   "os": get_backend().name,
                                   "error": {"code": "usage_error", "message": exc.format_message(), "os": get_backend().name}}, indent=2))
        else:
            exc.show()
        sys.exit(2)
    except click.exceptions.Exit as exc:
        sys.exit(exc.exit_code)


if __name__ == "__main__":
    main()
