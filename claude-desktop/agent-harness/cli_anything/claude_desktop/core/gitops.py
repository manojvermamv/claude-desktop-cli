"""Git and GitHub operations in a session's folder, run the way the app runs them."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat.base import run


def _exe(name: str, install_hint: str) -> str:
    path = shutil.which(name)
    if not path:
        raise CliError(f"{name}_not_found", f"'{name}' is not installed or not on PATH.", hint=install_hint)
    return path


def git(cwd: str | Path, *args: str, check: bool = True, timeout: float = 60) -> str:
    exe = _exe("git", "Install Git: https://git-scm.com/downloads")
    if not Path(cwd).is_dir():
        raise CliError("folder_missing", f"The session folder no longer exists: {cwd}")
    proc = run([exe, "-c", "core.quotepath=off", *args], cwd=cwd, timeout=timeout)
    if check and proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip().splitlines()
        if "not a git repository" in " ".join(msg).lower():
            raise CliError("not_a_git_repo", f"{cwd} is not a Git repository.",
                           hint="Diff, branch, commit and PR commands need a Git repository.")
        raise CliError("git_failed", f"git {' '.join(args[:2])} failed: {msg[-1] if msg else 'unknown error'}")
    return proc.stdout.replace("\r\n", "\n")


def gh(cwd: str | Path, *args: str, timeout: float = 60) -> str:
    exe = _exe("gh", "Install the GitHub CLI and run 'gh auth login': https://cli.github.com")
    proc = run([exe, *args], cwd=cwd, timeout=timeout)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip().splitlines()
        raise CliError("gh_failed", f"gh {' '.join(args[:2])} failed: {msg[-1] if msg else 'unknown error'}")
    return proc.stdout.replace("\r\n", "\n")


def status(cwd: str | Path) -> dict:
    out = git(cwd, "status", "--porcelain=v1", "--branch")
    lines = out.splitlines()
    head = lines[0][3:] if lines and lines[0].startswith("## ") else ""
    branch, _, rest = head.partition("...")
    ahead = behind = 0
    if "[" in rest:
        for part in rest[rest.index("[") + 1:rest.rindex("]")].split(","):
            part = part.strip()
            if part.startswith("ahead"):
                ahead = int(part.split()[1])
            elif part.startswith("behind"):
                behind = int(part.split()[1])
    files = [{"status": ln[:2].strip() or "?", "path": ln[3:]} for ln in lines[1:] if ln.strip()]
    return {"branch": branch.replace("No commits yet on ", ""), "upstream": rest.split(" ")[0] if rest else None,
            "ahead": ahead, "behind": behind, "clean": not files, "files": files}


def default_base(cwd: str | Path, preferred: str | None = None) -> str | None:
    """The branch the Changes pane compares against: the session's base branch, else main/master."""
    for ref in ([preferred] if preferred else []) + ["main", "master", "origin/main", "origin/master", "origin/HEAD"]:
        if git(cwd, "rev-parse", "--verify", "--quiet", ref, check=False).strip():
            return ref
    return None


def is_repo(cwd: str | Path) -> bool:
    return git(cwd, "rev-parse", "--is-inside-work-tree", check=False).strip() == "true"


def repos_under(cwd: str | Path, known: list[str] | None = None) -> list[str]:
    """Git repositories inside a folder that is not one itself: the app's known roots plus direct subfolders."""
    base = Path(cwd).resolve()
    found: list[str] = []
    for root in known or []:
        try:
            r = Path(root).resolve()
        except OSError:
            continue
        if r.is_dir() and base in r.parents and str(r) not in found:
            found.append(str(r))
    try:
        subs = sorted(d for d in base.iterdir() if d.is_dir() and (d / ".git").exists())
    except OSError:
        subs = []
    for d in subs:
        if str(d) not in found:
            found.append(str(d))
    return found


def ensure_repo(cwd: str | Path) -> None:
    """Fail with not_a_git_repo early: outside a repository 'git diff' prints usage text instead."""
    if git(cwd, "rev-parse", "--is-inside-work-tree", check=False).strip() != "true":
        raise CliError("not_a_git_repo", f"{cwd} is not a Git repository.",
                       hint="If the repository is a subfolder of the session folder, pass --dir <subfolder>.")


def _scope_args(cwd: str | Path, scope: str, base: str | None = None) -> list[str]:
    ensure_repo(cwd)
    if scope == "uncommitted":
        has_head = bool(git(cwd, "rev-parse", "--verify", "--quiet", "HEAD", check=False).strip())
        return ["HEAD"] if has_head else ["--cached"]
    if scope == "all":
        base = default_base(cwd, base)
        cur = git(cwd, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
        if base and base.split("/")[-1] != cur:
            return [base]  # the app compares the working tree with the base branch directly
        return _scope_args(cwd, "uncommitted")
    return [f"{scope}^", scope]  # a commit


def changed_files(cwd: str | Path, scope: str = "all", base: str | None = None) -> list[dict]:
    args = _scope_args(cwd, scope, base)
    out = git(cwd, "diff", "--numstat", *args)
    files = []
    for ln in out.splitlines():
        parts = ln.split("\t")
        if len(parts) == 3:
            binary = parts[0] == "-"
            files.append({"path": parts[2], "added": 0 if binary else int(parts[0]),
                          "removed": 0 if binary else int(parts[1]), "binary": binary, "untracked": False})
    if len(args) == 1:  # working-tree scopes also show untracked files, as the app does
        for ln in git(cwd, "ls-files", "--others", "--exclude-standard").splitlines():
            if ln:
                try:
                    added = len((Path(cwd) / ln).read_text(encoding="utf-8", errors="replace").splitlines())
                except OSError:
                    added = 0
                files.append({"path": ln, "added": added, "removed": 0, "binary": False, "untracked": True})
    return files


def diff(cwd: str | Path, scope: str = "all", path: str | None = None, context: int = 3,
         base: str | None = None) -> str:
    args = _scope_args(cwd, scope, base)
    cmd = ["diff", f"-U{context}", *args]
    if path:
        cmd += ["--", path]
    text = git(cwd, *cmd)
    if len(args) == 1:
        for f in changed_files(cwd, scope, base):
            if f["untracked"] and (not path or f["path"] == path):
                text += git(cwd, "diff", "--no-index", f"-U{context}", "--", os.devnull,
                            f["path"], check=False)
    return text


def discard(cwd: str | Path, paths: list[str]) -> list[str]:
    """Discard uncommitted changes to tracked files (untracked files are left alone)."""
    tracked = [p for p in paths if git(cwd, "ls-files", "--error-unmatch", "--", p, check=False).strip()]
    if tracked:
        git(cwd, "checkout", "HEAD", "--", *tracked)
    return tracked


def branches(cwd: str | Path) -> dict:
    cur = git(cwd, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
    names = [b for b in git(cwd, "branch", "--format=%(refname:short)").splitlines() if b]
    return {"current": cur, "branches": names}


def log(cwd: str | Path, limit: int = 10) -> list[dict]:
    out = git(cwd, "log", f"-{limit}", "--pretty=format:%H%x1f%an%x1f%aI%x1f%s", check=False)
    rows = []
    for ln in out.splitlines():
        parts = ln.split("\x1f")
        if len(parts) == 4:
            rows.append({"sha": parts[0], "author": parts[1], "date": parts[2], "subject": parts[3]})
    return rows


def worktrees(cwd: str | Path) -> list[dict]:
    rows, cur = [], {}
    for ln in git(cwd, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not ln:
            if cur:
                rows.append(cur)
            cur = {}
        elif ln.startswith("worktree "):
            cur["path"] = ln[9:]
        elif ln.startswith("branch "):
            cur["branch"] = ln[7:].replace("refs/heads/", "")
        elif ln.startswith("HEAD "):
            cur["head"] = ln[5:]
    return rows


def commit(cwd: str | Path, message: str, add_all: bool) -> dict:
    if not message.strip():
        raise CliError("empty_message", "A commit message is required.")
    if add_all:
        git(cwd, "add", "-A")
    if not git(cwd, "diff", "--cached", "--name-only").strip():
        raise CliError("nothing_to_commit", "No changes to commit.",
                       hint="Stage files first, or pass --all to stage everything.")
    git(cwd, "commit", "-m", message)
    return {"sha": git(cwd, "rev-parse", "HEAD").strip(), "message": message}


def push(cwd: str | Path, remote: str = "origin") -> dict:
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD").strip()
    git(cwd, "push", "-u", remote, branch, timeout=180)
    return {"remote": remote, "branch": branch}
