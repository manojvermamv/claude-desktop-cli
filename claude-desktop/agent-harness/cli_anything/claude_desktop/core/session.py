"""The CLI's own state: which app session is "current", with undo/redo of that selection.

This file belongs to the CLI (``~/.cli-anything/claude-desktop/state.json``). It is never
stored inside Claude Desktop's data and never changes the app.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from cli_anything.claude_desktop.plat import get_backend


def _locked_save_json(path: str | os.PathLike, data, **dump_kwargs) -> None:
    """Write JSON with exclusive file locking (truncate inside the lock)."""
    try:
        f = open(path, "r+", encoding="utf-8")
    except FileNotFoundError:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        f = open(path, "w", encoding="utf-8")
    with f:
        locked = False
        try:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            locked = True
        except (ImportError, OSError):
            pass  # Windows or an unsupported filesystem: proceed unlocked
        try:
            f.seek(0)
            f.truncate()
            json.dump(data, f, **dump_kwargs)
            f.flush()
        finally:
            if locked:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class Session:
    """Current-session pointer with history, undo and redo."""

    MAX_HISTORY = 50

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else get_backend().state_dir() / "state.json"
        self.current: str | None = None
        self.undo_stack: list[str | None] = []
        self.redo_stack: list[str | None] = []
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        self.current = data.get("current")
        self.undo_stack = list(data.get("undo") or [])
        self.redo_stack = list(data.get("redo") or [])

    def save(self) -> None:
        _locked_save_json(self.path, self.snapshot(), indent=2)

    def snapshot(self) -> dict:
        return {"current": self.current, "undo": self.undo_stack[-self.MAX_HISTORY:],
                "redo": self.redo_stack[-self.MAX_HISTORY:]}

    def use(self, session_id: str | None) -> None:
        if session_id == self.current:
            return
        self.undo_stack.append(self.current)
        self.redo_stack.clear()
        self.current = session_id
        self.save()

    def undo(self) -> str | None:
        if not self.undo_stack:
            return self.current
        self.redo_stack.append(self.current)
        self.current = self.undo_stack.pop()
        self.save()
        return self.current

    def redo(self) -> str | None:
        if not self.redo_stack:
            return self.current
        self.undo_stack.append(self.current)
        self.current = self.redo_stack.pop()
        self.save()
        return self.current
