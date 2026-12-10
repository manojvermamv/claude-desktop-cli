"""Read-only access to Claude Desktop's Code-session records and app state files.

Nothing in this module writes to the app's data. Token-bearing files are never opened.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat import get_backend

SESSION_PREFIX = "local_"
STATUSES = ("working", "needs_input", "failed", "idle", "archived")
# Files that hold credentials. Listed so nothing ever reads them by accident.
FORBIDDEN_FILES = {"config.json", "Cookies", "buddy-tokens.json", "ant-did"}


def read_json(path: Path, default: Any = None) -> Any:
    if path.name in FORBIDDEN_FILES:
        raise CliError("forbidden_file", f"{path.name} holds credentials and is never read.")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError("unreadable_file", f"Could not read {path}: {exc}") from exc


def iso(ms: int | float | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def sessions_root() -> Path:
    return get_backend().data_dir() / "claude-code-sessions"


def require_data() -> Path:
    backend = get_backend()
    root = sessions_root()
    if not root.is_dir():
        raise CliError(
            "no_session_data",
            f"No Claude Desktop Code-session data found at {root}.",
            hint=("Open Claude Desktop and start a Code session first, or point "
                  "CLAUDE_DESKTOP_DATA_DIR at the app's data folder. " + backend.official_build_note),
            os_name=backend.name,
        )
    return root


def _record_files() -> Iterable[Path]:
    root = require_data()
    yield from sorted(root.rglob(f"{SESSION_PREFIX}*.json"))


def live_processes() -> dict[str, dict]:
    """Map host session id -> process record from ~/.claude/sessions/<pid>.json."""
    out: dict[str, dict] = {}
    proc_dir = get_backend().claude_home() / "sessions"
    if not proc_dir.is_dir():
        return out
    for f in proc_dir.glob("*.json"):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        host = rec.get("hostSessionId")
        if host:
            out[host] = {k: rec.get(k) for k in ("pid", "status", "sessionId", "updatedAt", "statusUpdatedAt", "cwd", "name")}
    return out


def prefs() -> dict:
    cfg = read_json(get_backend().data_dir() / "claude_desktop_config.json", {}) or {}
    return (cfg.get("preferences") or {}).get("epitaxyPrefs") or {}


def pinned_ids() -> list[str]:
    p = prefs()
    ids = list(p.get("starred-local-code-sessions") or [])
    ids += list((p.get("dframe-local-slice") or {}).get("pinnedOrder") or [])
    out: list[str] = []
    for i in ids:
        sid = i.get("id") if isinstance(i, dict) else i
        if isinstance(sid, str) and sid not in out:
            out.append(sid)
    return out


def sections() -> list[dict]:
    out = []
    for scope, value in (prefs().get("dframe-code-sections") or {}).items():
        for s in value.get("sections") or []:
            out.append({"id": s.get("id"), "kind": s.get("kind"), "name": s.get("name", ""),
                        "order": s.get("order"), "sort_by": s.get("sortBy"),
                        "ascending": s.get("ascending"), "collapsed": s.get("collapsed"),
                        "shown": s.get("shown"), "scope": scope})
    return sorted(out, key=lambda s: (s["order"] is None, s["order"]))


def transcript_path(cwd: str, cli_session_id: str) -> Path | None:
    """Locate ~/.claude/projects/<slug>/<cliSessionId>.jsonl (slug rule can vary, so search)."""
    projects = get_backend().claude_home() / "projects"
    if not projects.is_dir() or not cli_session_id:
        return None
    slug = "".join(c if c.isalnum() else "-" for c in cwd or "")
    direct = projects / slug / f"{cli_session_id}.jsonl"
    if direct.is_file():
        return direct
    for hit in projects.glob(f"*/{cli_session_id}.jsonl"):
        return hit
    return None


def _status(rec: dict, proc: dict | None, pending_tool: bool | None = None) -> str:
    if rec.get("isArchived"):
        return "archived"
    if rec.get("interruptedAwaitingPerson"):
        return "needs_input"
    if proc and proc.get("status") in ("waiting", "blocked", "needs_input", "awaiting_input", "awaiting_approval"):
        return "needs_input"
    if proc and proc.get("status") == "busy":
        return "needs_input" if pending_tool else "working"
    summary = rec.get("postTurnSummary") or {}
    if summary.get("needs_action"):
        return "needs_input"
    if summary.get("status_category") in ("failed", "error", "blocked"):
        return "failed"
    # "unread" is not derivable: the app keeps read marks in its renderer storage, not in these files.
    return "idle"


MANUAL_MODES = ("default", "acceptEdits", "plan")


def waiting_on_tool(rec: dict, stale_seconds: float = 8.0, tail_bytes: int = 262144) -> bool:
    """True when a busy session in a manual permission mode has sat on an unanswered tool call.

    Reads only the tail of the transcript, so it stays cheap for very large sessions.
    """
    if rec.get("permissionMode") not in MANUAL_MODES:
        return False
    paths = session_transcripts(rec)
    if not paths:
        return False
    path = paths[-1]
    try:
        if time.time() - path.stat().st_mtime < stale_seconds:
            return False
        with open(path, "rb") as fh:
            fh.seek(max(0, path.stat().st_size - tail_bytes))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return False
    open_ids: list[str] = []
    for line in lines:
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("isSidechain") or not isinstance(r.get("message"), dict):
            continue
        content = r["message"].get("content")
        if not isinstance(content, list):
            if r.get("type") == "user":
                open_ids = []
            continue
        for b in content:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                open_ids.append(b.get("id"))
            elif isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in open_ids:
                open_ids.remove(b.get("tool_use_id"))
    return bool(open_ids)


def summarize(rec: dict, procs: dict[str, dict], pins: list[str]) -> dict:
    sid = rec.get("sessionId", "")
    proc = procs.get(sid)
    cwd = rec.get("cwd") or ""
    summary = rec.get("postTurnSummary") or {}
    pending = waiting_on_tool(rec) if proc and proc.get("status") == "busy" else False
    return {
        "id": sid,
        "title": rec.get("title") or "",
        "status": _status(rec, proc, pending),
        "project": Path(cwd).name if cwd else "",
        "cwd": cwd,
        "model": rec.get("model"),
        "effort": rec.get("effort"),
        "permission_mode": rec.get("permissionMode"),
        "archived": bool(rec.get("isArchived")),
        "pinned": sid in pins,
        "live": proc is not None,
        "pid": proc.get("pid") if proc else None,
        "created_at": iso(rec.get("createdAt")),
        "last_activity_at": iso(rec.get("lastActivityAt")),
        "completed_turns": rec.get("completedTurns") or 0,
        "branch": rec.get("sourceBranch"),
        "summary": summary.get("status_detail") or (rec.get("turnWrapUp") or {}).get("description") or "",
        "needs_action": summary.get("needs_action") or "",
        "forked_from": rec.get("forkedFromSessionId"),
        "started_by": (rec.get("spawnedFrom") or {}).get("sessionId") if isinstance(rec.get("spawnedFrom"), dict) else rec.get("spawnedFrom"),
        "link": f"claude://claude.ai/epitaxy/{sid}",
        "cli_session_id": rec.get("cliSessionId"),
    }


def load_records(raw: bool = False) -> list[dict]:
    """Every session record. Fields the app renamed are mapped back to the names the CLI uses
    (see core/overrides.py); raw=True returns the records exactly as stored."""
    from cli_anything.claude_desktop.core import overrides
    aliases = {} if raw else overrides.load()["record_fields"]
    out = []
    for f in _record_files():
        rec = read_json(f)
        if not isinstance(rec, dict):
            continue
        if not raw:
            for field, names in aliases.items():
                if rec.get(field) in (None, ""):
                    for name in names:
                        if rec.get(name) not in (None, ""):
                            rec[field] = rec[name]
                            break
            if not rec.get("sessionId") and f.stem.startswith(SESSION_PREFIX):
                rec["sessionId"] = f.stem  # the file is named after the session
        if raw or rec.get("sessionId"):
            rec["_file"] = str(f)
            out.append(rec)
    return out


def list_sessions(*, query: str = "", status: str = "", project: str = "", include_archived: bool = False,
                  only_archived: bool = False, pinned: bool | None = None, sort: str = "recency",
                  ascending: bool = False, limit: int = 0) -> list[dict]:
    procs, pins = live_processes(), pinned_ids()
    rows = [summarize(r, procs, pins) for r in load_records()]
    if only_archived:
        rows = [r for r in rows if r["archived"]]
    elif not include_archived:
        rows = [r for r in rows if not r["archived"]]
    if query:
        q = query.lower()
        rows = [r for r in rows if q in r["title"].lower() or q in r["cwd"].lower() or q in r["summary"].lower()]
    if status:
        if status not in STATUSES:
            raise CliError("bad_status", f"Unknown status '{status}'.", hint="One of: " + ", ".join(STATUSES))
        rows = [r for r in rows if r["status"] == status]
    if project:
        p = project.lower()
        rows = [r for r in rows if p == r["project"].lower() or p in r["cwd"].lower()]
    if pinned is not None:
        rows = [r for r in rows if r["pinned"] == pinned]
    keys = {"recency": "last_activity_at", "created": "created_at", "name": "title", "project": "project"}
    if sort not in keys:
        raise CliError("bad_sort", f"Unknown sort '{sort}'.", hint="One of: " + ", ".join(keys))
    natural_desc = sort in ("recency", "created")
    rows.sort(key=lambda r: (r[keys[sort]] or "").lower(), reverse=(natural_desc != ascending))
    return rows[:limit] if limit else rows


def group_sessions(rows: list[dict], by: str) -> dict[str, list[dict]]:
    if by not in ("project", "status", "none"):
        raise CliError("bad_group", f"Unknown grouping '{by}'.", hint="One of: project, status, none")
    if by == "none":
        return {"all": rows}
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r[by] or "(none)", []).append(r)
    return out


def find_record(ref: str) -> dict:
    """Resolve a session by id, id prefix, 'latest', or unique title substring."""
    recs = load_records()
    if not recs:
        raise CliError("no_sessions", "There are no Code sessions on this machine.")
    if ref in ("latest", "last"):
        return max(recs, key=lambda r: r.get("lastActivityAt") or 0)
    bare = ref[len(SESSION_PREFIX):] if ref.startswith(SESSION_PREFIX) else ref
    exact = [r for r in recs if r["sessionId"] == ref or r["sessionId"] == SESSION_PREFIX + bare
             or r.get("cliSessionId") == ref]
    if exact:
        return exact[0]
    pref = [r for r in recs if r["sessionId"][len(SESSION_PREFIX):].startswith(bare)] if len(bare) >= 4 else []
    if len(pref) == 1:
        return pref[0]
    by_title = [r for r in recs if ref.lower() in (r.get("title") or "").lower()]
    if len(by_title) == 1:
        return by_title[0]
    if len(pref) > 1 or len(by_title) > 1:
        names = [f"{r['sessionId']} ({r.get('title')})" for r in (pref or by_title)][:8]
        raise CliError("ambiguous_session", f"'{ref}' matches more than one session.",
                       hint="Use a full id. Matches: " + "; ".join(names))
    raise CliError("session_not_found", f"No session matches '{ref}'.",
                   hint="Run 'sessions list --all' to see ids and titles.")


def session_transcripts(rec: dict) -> list[Path]:
    """All transcript files of a session, oldest first (a session can span several CLI ids)."""
    ids = list(rec.get("priorCliSessionIds") or []) + [rec.get("cliSessionId")]
    cwds = [rec.get("cwd") or "", rec.get("originCwd") or ""]
    out: list[Path] = []
    for cid in ids:
        for cwd in cwds:
            p = transcript_path(cwd, cid) if cid else None
            if p and p not in out:
                out.append(p)
                break
    return out


def session_detail(rec: dict) -> dict:
    row = summarize(rec, live_processes(), pinned_ids())
    paths = session_transcripts(rec)
    row.update({
        "origin_cwd": rec.get("originCwd"),
        "extra_folders": rec.get("shellFolders") or [],
        "title_source": rec.get("titleSource"),
        "previous_titles": rec.get("previousTitles") or [],
        "last_focused_at": iso(rec.get("lastFocusedAt")),
        "git_roots": [a.get("gitRoot") for a in rec.get("gitAnchors") or []],
        "connectors": [{"name": s.get("name"), "url": s.get("url"), "tools": len(s.get("tools") or [])}
                       for s in rec.get("remoteMcpServersConfig") or []],
        "view_mode": (rec.get("sessionSettings") or {}).get("viewMode"),
        "transcripts": [str(p) for p in paths],
        "record_file": rec.get("_file"),
    })
    return row


def _trust_records() -> dict | None:
    """folder -> trusted flag from Claude Code's own project list (~/.claude.json).

    That file can also hold account details or an API key. It has to be parsed as a whole, but only
    projects.<folder>.hasTrustDialogAccepted is taken from it: nothing else is kept, returned or logged.
    Claude Desktop keeps a separate trust decision, so True here does not rule out its own dialog.
    """
    backend = get_backend()
    import os
    from cli_anything.claude_desktop.plat.base import ENV_CLAUDE_HOME
    path = (backend.claude_home() if os.environ.get(ENV_CLAUDE_HOME) else backend.home()) / ".claude.json"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            projects = (json.load(fh) or {}).get("projects") or {}
    except (OSError, json.JSONDecodeError):
        return None
    return {str(k): bool((v or {}).get("hasTrustDialogAccepted")) for k, v in projects.items() if isinstance(v, dict)}


def trusted_folders() -> list[str]:
    return sorted(k for k, v in (_trust_records() or {}).items() if v)


def workspace_trusted(cwd: str) -> bool | None:
    """True when the folder (or a folder above it) was trusted before, False when not, None when unknown.

    False means the app will ask "Trust this workspace?" when a session starts there.
    """
    records = _trust_records()
    if records is None or not cwd:
        return None
    folder = Path(cwd)
    for candidate in [folder, *folder.parents]:
        if records.get(str(candidate)):
            return True
    return False


def waiting_markers() -> list[str]:
    out = []
    for d in sessions_root().rglob("waiting-input"):
        if d.is_dir():
            out += [p.name for p in d.iterdir()]
    return out


def deleted_ids() -> list[str]:
    return sorted(p.name[len("deleted_"):] for p in sessions_root().rglob("deleted_*"))


def presets() -> list[dict]:
    data = read_json(get_backend().data_dir() / "ccd-session-presets.json", {}) or {}
    out = []
    for account in (data.get("byAccount") or {}).values():
        for p in account.get("presets") or []:
            target, settings = p.get("target") or {}, p.get("settings") or {}
            out.append({"id": p.get("id"), "name": p.get("name"), "kind": target.get("kind"),
                        "cwd": target.get("cwd"), "model": settings.get("modelId"),
                        "effort": settings.get("effort"), "worktree": settings.get("worktree"),
                        "last_used_at": iso(p.get("lastUsedAt"))})
    return out


def scheduled_tasks() -> list[dict]:
    out = []
    for f in sessions_root().rglob("scheduled-tasks.json"):
        out += (read_json(f, {}) or {}).get("scheduledTasks") or []
    return out


def window_state() -> dict:
    backend = get_backend()
    state = read_json(backend.data_dir() / "window-state.json", {}) or {}
    pane = (prefs().get("desktop-frame.paneStore.v1") or {}).get("state") or {}
    return {"bounds": {k: state.get(k) for k in ("x", "y", "width", "height")},
            "maximized": state.get("isMaximized"), "full_screen": state.get("isFullScreen"),
            "row_split": pane.get("rowSplit"), "extra_panes": pane.get("extraPanesByMode") or {},
            "last_primary_session": (pane.get("lastPrimaryCodeSession") or {}).get("id"),
            "files_tree_width": prefs().get("epitaxy-files-tree-width")}


def wait_for(predicate, timeout: float, interval: float = 1.0):
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            return None
        time.sleep(interval)
