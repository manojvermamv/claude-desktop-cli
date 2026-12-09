"""Projects: the folders Code sessions run in, plus per-folder files the app reads."""

from __future__ import annotations

import json
import os
from pathlib import Path

from cli_anything.claude_desktop.core import store
from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat import get_backend

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", "Pods"}


def list_projects() -> list[dict]:
    """Every folder that has at least one session, most recently used first."""
    out: dict[str, dict] = {}
    for row in store.list_sessions(include_archived=True):
        p = out.setdefault(row["cwd"], {"cwd": row["cwd"], "name": row["project"], "sessions": 0,
                                        "archived": 0, "last_activity_at": row["last_activity_at"],
                                        "exists": Path(row["cwd"]).is_dir() if row["cwd"] else False})
        p["sessions"] += 1
        p["archived"] += 1 if row["archived"] else 0
        if (row["last_activity_at"] or "") > (p["last_activity_at"] or ""):
            p["last_activity_at"] = row["last_activity_at"]
    order = store.prefs()
    pinned_order = next((v for k, v in order.items() if k.startswith("code-projects-order")), [])
    rows = sorted(out.values(), key=lambda p: p["last_activity_at"] or "", reverse=True)
    for r in rows:
        r["sidebar_order"] = pinned_order.index(r["cwd"]) if r["cwd"] in pinned_order else None
    return rows


def info(cwd: str | Path) -> dict:
    """What the app would find in a project folder."""
    root = Path(cwd).expanduser()
    if not root.is_dir():
        raise CliError("folder_missing", f"Folder not found: {root}")
    launch = read_launch(root)
    return {
        "cwd": str(root),
        "is_git_repo": (root / ".git").exists(),
        "has_claude_md": (root / "CLAUDE.md").is_file(),
        "has_mcp_json": (root / ".mcp.json").is_file(),
        "has_settings": (root / ".claude" / "settings.json").is_file(),
        "dev_servers": [c.get("name") for c in launch],
        "worktrees_dir": str(root / ".claude" / "worktrees") if (root / ".claude" / "worktrees").is_dir() else None,
        "memory_files": memory_files(root),
    }


def open_project(cwd: str | Path) -> dict:
    """Open a project folder: its info plus the sessions that run in it."""
    root = Path(cwd).expanduser()
    data = info(root)
    data["sessions"] = [r for r in store.list_sessions(include_archived=True) if r["cwd"] == str(root)]
    return data


def list_profiles() -> list[dict]:
    """Saved environments (the app's start profiles: folder, model, effort, worktree)."""
    return store.presets()


# There is no create_project / save_project: the CLI never writes Claude Desktop's data.


def read_launch(root: Path) -> list[dict]:
    path = Path(root) / ".claude" / "launch.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError("bad_launch_json", f"{path} is not valid JSON: {exc}") from exc
    return [c for c in data.get("configurations") or [] if isinstance(c, dict)]


def memory_dir(root: Path) -> Path:
    slug = "".join(c if c.isalnum() else "-" for c in str(root))
    return get_backend().claude_home() / "projects" / slug / "memory"


def memory_files(root: Path) -> list[str]:
    d = memory_dir(Path(root))
    return sorted(p.name for p in d.glob("*.md")) if d.is_dir() else []


def file_tree(root: str | Path, *, depth: int = 2, show_hidden: bool = False, limit: int = 2000) -> list[dict]:
    """A listing like the Files pane: folders first, skipping heavy build folders."""
    root = Path(root).expanduser()
    if not root.is_dir():
        raise CliError("folder_missing", f"Folder not found: {root}")
    out: list[dict] = []

    def walk(d: Path, level: int) -> None:
        if level > depth or len(out) >= limit:
            return
        try:
            entries = sorted(os.scandir(d), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
        except OSError:
            return
        for e in entries:
            if len(out) >= limit:
                return
            if not show_hidden and e.name.startswith(".") and e.name not in (".claude", ".github"):
                continue
            is_dir = e.is_dir(follow_symlinks=False)
            rel = Path(e.path).relative_to(root).as_posix()  # forward slashes on every OS
            out.append({"path": rel, "type": "dir" if is_dir else "file", "depth": level,
                        "size": None if is_dir else e.stat(follow_symlinks=False).st_size})
            if is_dir and e.name not in SKIP_DIRS:
                walk(Path(e.path), level + 1)

    walk(root, 1)
    return out


def resolve_in(root: str | Path, rel: str) -> Path:
    """Resolve a path inside a project folder, refusing to leave it."""
    base = Path(root).expanduser().resolve()
    target = (base / rel).resolve()
    if base != target and base not in target.parents:
        raise CliError("outside_project", f"{rel} is outside the session folder {base}.")
    if not target.exists():
        raise CliError("file_missing", f"No such file in the session folder: {rel}")
    return target
