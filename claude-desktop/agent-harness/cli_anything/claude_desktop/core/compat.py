"""Compatibility check: does this Claude Desktop build still look the way the CLI expects?

Everything here is read-only. Each check answers pass / warn / fail / unknown:
  fail     something the CLI relies on is gone or changed; the named commands will misbehave
  warn     it still works, but differs from what was verified
  unknown  it cannot be checked from here (no data yet, no permission, another OS)
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from cli_anything.claude_desktop.core import dialogs, overrides, store, transcript
from cli_anything.claude_desktop.core.session import _locked_save_json
from cli_anything.claude_desktop.plat import get_backend

# The app build every route was last checked against by hand.
VERIFIED_APP_VERSION = "18.57950.2"
VERIFIED_APP_VERSIONS = ("18.57950.1", "18.57950.2")

# Session record fields the CLI reads, with the commands that depend on them.
RECORD_REQUIRED = {"sessionId": "every command", "cwd": "project, changes, git, files",
                   "cliSessionId": "chat and every transcript read"}
RECORD_EXPECTED = {"title": "sessions list", "lastActivityAt": "sorting and 'latest'", "createdAt": "sessions list",
                   "permissionMode": "approvals list", "model": "sessions show"}
KNOWN_PROCESS_STATES = {"busy", "idle", "waiting", "blocked", "needs_input", "awaiting_input", "awaiting_approval"}

# Text the app bundle must contain for a route to exist: (marker, what depends on it).
BUNDLE_MARKERS = [
    ("code/new", "sessions new (the new-session link)"),
    ('getAll("folder")', "sessions new --folder / --project / --preset"),
    ('getAll("file")', "sessions new --file"),
    ("/epitaxy", "sessions switch and every command that opens a session"),
    ("claude-code-sessions", "the session list"),
    ("cliSessionId", "transcript lookup"),
    ("lastActivityAt", "sorting and 'latest'"),
    ("postTurnSummary", "needs_input and failed status"),
    ("interruptedAwaitingPerson", "needs_input status"),
    ("permissionMode", "approvals list"),
    ("hostSessionId", "live and working status"),
    ("ccd-session-presets", "sessions presets, sessions new --preset"),
    ("epitaxyPrefs", "pins and sidebar sections"),
    ("hasTrustDialogAccepted", "the workspace_trust reason"),
]


def _check(name: str, status: str, detail: str, affects: str = "") -> dict:
    out = {"check": name, "status": status, "detail": detail}
    if affects and status in ("fail", "warn"):
        out["affects"] = affects
    return out


def baseline_path() -> Path:
    return get_backend().state_dir() / "compat.json"


def load_baseline() -> dict:
    try:
        with open(baseline_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_baseline(app_version: str | None, cli_version: str, summary: dict) -> dict:
    data = {"app_version": app_version, "cli_version": cli_version, "summary": summary,
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _locked_save_json(baseline_path(), data, indent=2)
    return data


def bundle_file() -> Path | None:
    """The app's packed code (app.asar), where this OS keeps it."""
    app = get_backend().app_path()
    if not app:
        return None
    roots = [app / "Contents" / "Resources", app / "resources", app.parent / "resources", app.parent.parent / "resources"]
    for root in roots:
        if (root / "app.asar").is_file():
            return root / "app.asar"
    return None


def check_version(baseline: dict) -> list[dict]:
    b = get_backend()
    version = b.app_version()
    if not b.is_app_installed():
        return [_check("app_version", "fail", "Claude Desktop is not installed.", "every command that opens the app")]
    if not version:
        return [_check("app_version", "unknown", f"The app version cannot be read on {b.display_name}.")]
    out = []
    if version in VERIFIED_APP_VERSIONS:
        out.append(_check("app_version", "pass", f"{version} is the build the CLI was verified against."))
    else:
        out.append(_check("app_version", "warn",
                          f"The app is {version}; the CLI was verified against {VERIFIED_APP_VERSION}. "
                          "The checks below show whether anything it relies on changed.", "key-press commands (not checkable here)"))
    seen = baseline.get("app_version")
    if seen and seen != version:
        out.append(_check("app_updated_since_baseline", "warn",
                          f"The app changed from {seen} to {version} since the baseline of {baseline.get('saved_at')}.",
                          "everything, until this check passes"))
    elif seen:
        out.append(_check("app_updated_since_baseline", "pass", f"Same app build as the saved baseline ({seen})."))
    return out


def check_records() -> list[dict]:
    if not store.sessions_root().is_dir():
        return [_check("session_records", "fail", f"No session folder at {store.sessions_root()}.", "every read command")]
    try:
        recs = store.load_records()
    except Exception as exc:  # an unreadable record is itself the finding
        return [_check("session_records", "fail", f"Session records could not be read: {exc}", "every read command")]
    if not recs:
        return [_check("session_records", "unknown", "There are no Code sessions yet, so their format cannot be checked.")]
    recs = sorted(recs, key=lambda r: r.get("lastActivityAt") or 0, reverse=True)[:25]  # newest: written by this build
    out = []
    missing = {k: sum(1 for r in recs if r.get(k) in (None, "")) for k in RECORD_REQUIRED}
    bad = {k: n for k, n in missing.items() if n}
    out.append(_check("session_record_fields", "fail" if bad else "pass",
                      (f"Required fields missing in the {len(recs)} newest records: " + ", ".join(f"{k} ({n})" for k, n in bad.items()))
                      if bad else f"All required fields are present in the {len(recs)} newest records.",
                      "; ".join(RECORD_REQUIRED[k] for k in bad)))
    soft = {k: sum(1 for r in recs if k not in r) for k in RECORD_EXPECTED}
    gone = [k for k, n in soft.items() if n == len(recs)]
    out.append(_check("session_record_optional_fields", "warn" if gone else "pass",
                      ("No record has: " + ", ".join(gone)) if gone else "The optional fields the CLI shows are still written.",
                      "; ".join(RECORD_EXPECTED[k] for k in gone)))
    stamps = [r.get("lastActivityAt") for r in recs if r.get("lastActivityAt")]
    if stamps and not all(isinstance(s, (int, float)) and 1e12 < s < 1e14 for s in stamps):
        out.append(_check("session_record_timestamps", "fail", "lastActivityAt is no longer a millisecond timestamp.",
                          "sorting, 'latest', waiting times"))
    return out


def check_transcripts() -> list[dict]:
    try:
        recs = sorted(store.load_records(), key=lambda r: r.get("lastActivityAt") or 0, reverse=True)[:8]
    except Exception:
        return []
    if not recs:
        return [_check("transcripts", "unknown", "No session to read a transcript from.")]
    with_file = [(r, store.session_transcripts(r)) for r in recs]
    found = [(r, p) for r, p in with_file if p]
    if not found:
        return [_check("transcripts", "fail",
                       f"None of the {len(recs)} newest sessions has a transcript under {get_backend().claude_home() / 'projects'}.",
                       "chat, approvals, terminal, browser, tasks, usage")]
    out = [_check("transcripts", "pass" if len(found) == len(recs) else "warn",
                  f"{len(found)} of the {len(recs)} newest sessions have a transcript file.",
                  "chat read on the sessions without one (a session with no message yet has none)")]
    rec, paths = found[0]
    rows = transcript.read_records(paths)
    conv = transcript.Conversation(rows)
    kinds = {r.get("type") for r in rows}
    if rows and not conv.messages:
        out.append(_check("transcript_format", "fail",
                          f"The newest transcript has {len(rows)} records but no readable message (record types: "
                          + ", ".join(sorted(str(k) for k in kinds)) + ").", "chat read, chat send verification"))
    elif not rows:
        out.append(_check("transcript_format", "unknown", "The newest transcript is empty."))
    else:
        roles = {m["role"] for m in conv.messages}
        out.append(_check("transcript_format", "pass" if roles >= {"user", "assistant"} else "warn",
                          f"The newest transcript parses: {len(conv.messages)} messages, {len(conv.tool_calls)} tool calls.",
                          "chat read (only one side of the conversation was recognised)"))
    return out


def check_processes() -> list[dict]:
    procs = store.live_processes()
    if not procs:
        return [_check("live_process_records", "unknown", "No session is running, so its process record cannot be checked.")]
    states = {str(p.get("status")) for p in procs.values()}
    odd = sorted(states - KNOWN_PROCESS_STATES)
    return [_check("live_process_records", "warn" if odd else "pass",
                   ("Unknown process state(s): " + ", ".join(odd)) if odd else
                   f"{len(procs)} running session(s) report known states ({', '.join(sorted(states))}).",
                   "working / needs_input status, approvals list")]


def check_app_files() -> list[dict]:
    data = get_backend().data_dir()
    out = []
    cfg = data / "claude_desktop_config.json"
    try:
        prefs = store.prefs() if cfg.is_file() else None
        out.append(_check("app_preferences", "unknown" if prefs is None else ("pass" if prefs else "warn"),
                          "No preferences file yet." if prefs is None else
                          ("Sidebar preferences are readable." if prefs else "The preferences file has no Code-mode section."),
                          "pins and sidebar sections"))
    except Exception as exc:
        out.append(_check("app_preferences", "fail", f"Preferences could not be read: {exc}", "pins and sidebar sections"))
    try:
        rows = store.presets()
        usable = all(isinstance(r.get("name"), str) for r in rows)
        out.append(_check("saved_environments", "unknown" if not rows else ("pass" if usable else "fail"),
                          "No saved environment to check." if not rows else
                          (f"{len(rows)} saved environment(s) are readable." if usable else "Saved environments no longer carry a name."),
                          "sessions presets, sessions new --preset"))
    except Exception as exc:
        out.append(_check("saved_environments", "fail", f"Saved environments could not be read: {exc}",
                          "sessions presets, sessions new --preset"))
    trust = store._trust_records()
    out.append(_check("trust_record", "unknown" if trust is None else "pass",
                      "The trust record is not readable; an untrusted folder cannot be detected from files." if trust is None
                      else f"The trust record lists {len(trust)} folder(s)."))
    return out


def check_bundle() -> list[dict]:
    path = bundle_file()
    if path is None:
        return [_check("app_bundle", "unknown", "The app's packed code was not found, so its links and field names cannot be checked.")]
    try:
        blob = path.read_bytes()
    except OSError as exc:
        return [_check("app_bundle", "unknown", f"The app's packed code could not be read: {exc}")]
    out = []
    for marker, affects in BUNDLE_MARKERS:
        present = marker.encode() in blob
        out.append(_check(f"bundle:{marker}", "pass" if present else "fail",
                          "Still present in the app." if present else "No longer present in the app.", affects))
    return out


def check_window() -> list[dict]:
    b = get_backend()
    if b.name != "macos":
        return [_check("window_reading", "unknown", f"The app window cannot be read on {b.display_name}.")]
    nodes = b.window_nodes()
    if nodes is None:
        return [_check("window_reading", "unknown",
                       "The window was not read (the app is not running, or the input permission is missing), so the "
                       "message box and dialog checks could not be confirmed.")]
    boxes = dialogs.message_boxes(nodes)
    out = [_check("window_reading", "pass", f"The window is readable ({len(nodes)} elements).")]
    if boxes:
        out.append(_check("message_box", "pass", "The message box is found by its name ('Prompt')."))
    else:
        out.append(_check("message_box", "warn",
                          "No text area named 'Prompt' is on screen. If a session is open, the app renamed the message box.",
                          "chat composer, chat clear-composer, the empty-box and paste checks of chat send"))
    return out


def _newest_raw(limit: int = 25) -> list[dict]:
    try:
        recs = store.load_records(raw=True)
    except Exception:
        return []
    stamp = lambda r: next((v for v in (r.get("lastActivityAt"), r.get("createdAt")) if isinstance(v, (int, float))), 0)
    return sorted(recs, key=stamp, reverse=True)[:limit]


def _renamed_field(field: str, recs: list[dict]) -> str | None:
    """The key that now carries what `field` used to: found by what its values are, not by its name."""
    if not recs or any(r.get(field) not in (None, "") for r in recs):
        return None  # the field is still written
    projects = get_backend().claude_home() / "projects"
    if field == "cliSessionId":
        stems = {p.stem for p in projects.glob("*/*.jsonl")} if projects.is_dir() else set()
        fits = lambda v: isinstance(v, str) and v in stems
    elif field == "cwd":
        # An existing folder is not enough (a cache folder is one too). A session folder is one the app
        # keeps transcripts for: ~/.claude/projects/<folder name with every non-alphanumeric as "-">.
        slugs = {p.name for p in projects.iterdir() if p.is_dir()} if projects.is_dir() else set()
        fits = lambda v: (isinstance(v, str) and Path(v).is_absolute() and Path(v).is_dir()
                          and "".join(c if c.isalnum() else "-" for c in v) in slugs)
    else:
        return None
    score: dict[str, int] = {}
    for r in recs:
        for k, v in r.items():
            if fits(v):
                score[k] = score.get(k, 0) + 1
    if field == "cwd":  # several keys can hold a folder: prefer the one that says so, never the "origin" one
        named = {k: n for k, n in score.items() if any(x in k.lower() for x in ("cwd", "folder", "dir", "workspace")) and "origin" not in k.lower()}
        score = named or {k: n for k, n in score.items() if "origin" not in k.lower()}
    best = sorted(score.items(), key=lambda kv: kv[1], reverse=True)
    if not best or best[0][1] * 2 < len(recs) or (len(best) > 1 and best[1][1] == best[0][1]):
        return None  # nothing fits, or two keys fit equally: do not guess
    return best[0][0]


def fix() -> dict:
    """Repair what can be worked out from the data itself. Only the CLI's own overrides file is written."""
    applied, manual = [], []
    recs = _newest_raw()
    for field in ("cliSessionId", "cwd"):
        if recs and all(r.get(field) in (None, "") for r in recs) and not overrides.load()["record_fields"].get(field):
            new = _renamed_field(field, recs)
            if new:
                overrides.add_record_alias(field, new)
                applied.append({"fix": "record_field", "field": field, "now_read_from": new,
                                "detail": f"Session records no longer have '{field}'; its values are now in '{new}'."})
            else:
                manual.append({"problem": f"Session records no longer have '{field}' and no single field carries its values.",
                               "do": "Report it: the CLI needs a code change for this app build."})
    b = get_backend()
    nodes = b.window_nodes() if b.name == "macos" else None
    if nodes is not None and not dialogs.message_boxes(nodes):
        names = [n for n in dict.fromkeys(dialogs.text_areas(nodes)) if "find" not in n.lower() and "search" not in n.lower()]
        if len(names) == 1:
            overrides.add_message_box_name(names[0])
            applied.append({"fix": "message_box_name", "now_named": names[0],
                            "detail": f"The message box is now found by the name '{names[0]}'."})
        elif names:
            manual.append({"problem": "The message box is not named 'Prompt' any more and several text areas are on screen: "
                                      + ", ".join(names[:6]),
                           "do": "Open one session with no other pane, then run 'app compat --fix' again."})
    manual.append({"problem": "A keyboard shortcut the app moved cannot be detected from files.",
                   "do": "If a UI command does nothing, look the key up in the app ('shortcuts show') and run "
                         "'shortcuts set <name> <combo>', for example: shortcuts set toggle-diff cmd+shift+g"})
    return {"applied": applied, "needs_a_person": manual, "overrides_file": str(overrides.path()),
            "overrides": overrides.load()}


def run(cli_version: str) -> dict:
    """Run every check and sum them up."""
    baseline = load_baseline()
    checks: list[dict] = []
    for part in (lambda: check_version(baseline), check_records, check_transcripts, check_processes,
                 check_app_files, check_bundle, check_window):
        try:
            checks += part()
        except Exception as exc:  # one broken check must not hide the others
            checks.append(_check(getattr(part, "__name__", "check"), "fail", f"The check itself failed: {type(exc).__name__}: {exc}"))
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in ("pass", "warn", "fail", "unknown")}
    result = "fail" if counts["fail"] else ("warn" if counts["warn"] else "pass")
    active = overrides.load()
    if any(active.values()):
        checks.append(_check("overrides_in_use", "warn",
                             "Adjustments for a changed app are active: " + json.dumps({k: v for k, v in active.items() if v}),
                             "nothing; listed so you know the CLI is not reading the app the default way"))
        counts["warn"] += 1
        result = "warn" if result == "pass" else result
    return {"result": result, "compatible": result != "fail", "summary": counts,
            "app_version": get_backend().app_version(), "verified_app_version": VERIFIED_APP_VERSION,
            "cli_version": cli_version, "baseline": baseline or None, "checks": checks,
            "not_checked": "Keyboard shortcuts and menus can only be confirmed by pressing them. After an update, try "
                           "one harmless UI command (for example 'changes pane' twice) and confirm it on screen."}
