"""End-to-end tests.

TestCLISubprocess  - the installed command against a generated data folder (runs in CI).
TestClipboard      - marker needs_clipboard: real system clipboard round trips.
TestRealApp        - marker real_app: the real Claude Desktop install and its real session data.
TestRealDisplay    - marker real_display: sends real key presses (opt in: CLAUDE_DESKTOP_UI_E2E=1).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from cli_anything.claude_desktop.tests.conftest import C1, ENV_KEYS, S1, S2


def _resolve_cli(name):
    """Resolve installed CLI command; falls back to python -m for dev.

    Set env CLI_ANYTHING_FORCE_INSTALLED=1 to require the installed command.
    """
    force = os.environ.get("CLI_ANYTHING_FORCE_INSTALLED", "").strip() == "1"
    path = shutil.which(name) or shutil.which(name, path=str(Path(sys.executable).parent))
    if path:
        print(f"[_resolve_cli] Using installed command: {path}")
        return [path]
    if force:
        raise RuntimeError(f"{name} not found in PATH. Install with: pip install -e .")
    module = "cli_anything.claude_desktop"
    print(f"[_resolve_cli] Falling back to: {sys.executable} -m {module}")
    return [sys.executable, "-m", module]


CLI_BASE = _resolve_cli("cli-anything-claude-desktop")


def _run(args, env=None, check=False):
    full_env = dict(os.environ)
    if env is not None:
        for key in ENV_KEYS:
            full_env.pop(key, None)
        full_env.update(env)
    full_env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(CLI_BASE + list(args), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=check, env=full_env, stdin=subprocess.DEVNULL)


def _json(args, env=None):
    proc = _run(["--json", *args], env)
    assert proc.stdout.strip(), f"no output for {args}: {proc.stderr}"
    return proc.returncode, json.loads(proc.stdout)


class TestCLISubprocess:
    def test_help(self):
        proc = _run(["--help"])
        assert proc.returncode == 0 and "sessions" in proc.stdout and "side-chat" in proc.stdout

    def test_version(self):
        assert "1.0.0" in _run(["--version"]).stdout

    def test_module_entry_point(self):
        proc = subprocess.run([sys.executable, "-m", "cli_anything.claude_desktop", "--help"],
                              capture_output=True, text=True, encoding="utf-8")
        assert proc.returncode == 0 and "Code mode" in proc.stdout

    def test_list_json(self, fake_env):
        code, out = _json(["sessions", "list", "--all"], fake_env["env"])
        assert code == 0 and out["data"]["count"] == 3 and out["os"] in ("macos", "windows", "linux")

    def test_read_every_prompt_and_reply_in_order(self, fake_env):
        code, out = _json(["chat", "turns", "-s", S1], fake_env["env"])
        turns = out["data"]["turns"]
        assert [t["prompt"] for t in turns] == ["Write a hello function in Python", "Run the tests and open the docs page",
                                                 "Unicode check: café ✓ 日本語"]
        assert turns[0]["reply"].startswith("Here it is:") and "café ✓ 日本語" in turns[2]["reply"]

    def test_scroll_top_to_bottom_and_back(self, fake_env):
        down = _json(["chat", "read", "-s", S1], fake_env["env"])[1]["data"]["messages"]
        up = _json(["chat", "read", "-s", S1, "--reverse"], fake_env["env"])[1]["data"]["messages"]
        assert [m["uuid"] for m in down] == [m["uuid"] for m in reversed(up)] and len(down) == 9

    def test_export_real_files(self, fake_env, tmp_path):
        md, zp = tmp_path / "out" / "t.md", tmp_path / "out" / "t.zip"
        code, out = _json(["chat", "export", "-s", S1, "-o", str(md)], fake_env["env"])
        assert code == 0 and md.is_file() and out["data"]["file_size"] == md.stat().st_size > 200
        text = md.read_text(encoding="utf-8")
        assert text.startswith("# Hello function") and "Run the tests and open the docs page" in text
        code, out = _json(["sessions", "export", "-s", S1, "-o", str(zp), "--format", "zip"], fake_env["env"])
        assert code == 0 and zp.read_bytes()[:4] == b"PK\x03\x04"
        with zipfile.ZipFile(zp) as zf:
            assert zf.testzip() is None and f"transcript/{C1}.jsonl" in zf.namelist()
        print(f"\n  Markdown: {md} ({md.stat().st_size:,} bytes)\n  Zip: {zp} ({zp.stat().st_size:,} bytes)")
        assert _json(["chat", "export", "-s", S1, "-o", str(md)], fake_env["env"])[1]["error"]["code"] == "file_exists"

    def test_git_workflow(self, fake_env):
        if not shutil.which("git"):
            pytest.skip("git is not installed")
        cwd = fake_env["proj_a"]
        for a in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "T"],
                  ["add", "-A"], ["commit", "-q", "-m", "init"]):
            subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
        (cwd / "a.py").write_text("def hello():\n    return 'changed'\n", encoding="utf-8", newline="\n")
        env = fake_env["env"]
        files = _json(["changes", "files", "-s", S1], env)[1]["data"]
        assert files["count"] == 1 and files["files"][0]["path"] == "a.py" and files["added"] == 1
        assert "+    return 'changed'" in _json(["changes", "diff", "-s", S1], env)[1]["data"]["diff"]
        assert _json(["git", "status", "-s", S1], env)[1]["data"]["branch"] == "main"
        sha = _json(["git", "commit", "-s", S1, "-m", "change hello", "--all"], env)[1]["data"]["sha"]
        assert _json(["git", "log", "-s", S1, "-n", "1"], env)[1]["data"]["commits"][0]["sha"] == sha
        assert _json(["changes", "diff", "-s", S1], env)[1]["data"]["empty"] is True
        assert _json(["git", "push", "-s", S1], env)[0] == 2  # refuses without --yes

    def test_pending_approval_is_visible_but_not_approvable(self, fake_env):
        env = fake_env["env"]
        assert _json(["sessions", "list", "--status", "needs_input"], env)[1]["data"]["sessions"][0]["id"] == S2
        assert _json(["approvals", "list"], env)[1]["data"]["pending"][0]["input"]["command"] == "rm -rf build"
        code, out = _json(["approvals", "approve", "-s", S2], env)
        assert code == 4 and out["error"]["code"] == "human_decision_required"

    def test_ui_dry_run_never_touches_the_app(self, fake_env):
        code, out = _json(["--dry-run", "chat", "send", "-s", S1, "hello"], fake_env["env"])
        assert code == 0 and out["data"]["executed"] is False and out["data"]["steps"][2] == {"do": "paste", "text": "hello"}

    def test_error_envelope_and_exit_codes(self, fake_env):
        env = fake_env["env"]
        assert _json(["sessions", "show", "-s", "missing-session"], env)[0] == 1
        assert _json(["sessions", "delete", "-s", S1], env)[0] == 3
        proc = _run(["sessions", "show", "-s", "missing-session"], env)
        assert proc.returncode == 1 and "session_not_found" in proc.stderr and not proc.stdout.strip()

    def test_usage_error_is_json_too(self, fake_env):
        proc = _run(["--json", "chat", "copy-code", "not-a-number", "-s", S1], fake_env["env"])
        assert proc.returncode == 2 and json.loads(proc.stdout)["error"]["code"] == "usage_error"

    def test_no_data_folder_message(self, tmp_path):
        env = {"CLAUDE_DESKTOP_DATA_DIR": str(tmp_path / "none"), "CLAUDE_CONFIG_DIR": str(tmp_path / "none2")}
        code, out = _json(["sessions", "list"], env)
        assert code == 1 and out["error"]["code"] == "no_session_data" and out["error"]["os"]

    def test_repl_runs_commands(self, fake_env):
        full_env = dict(os.environ, **fake_env["env"], PYTHONIOENCODING="utf-8")
        proc = subprocess.run(CLI_BASE, input="sessions list --json\nbogus-command\nexit\n", capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=full_env)
        assert proc.returncode == 0 and '"command": "sessions list"' in proc.stdout

    def test_same_output_under_forced_backends(self, fake_env):
        outs = []
        for name in ("macos", "windows", "linux"):
            env = dict(fake_env["env"], CLI_ANYTHING_CLAUDE_DESKTOP_PLATFORM=name)
            code, out = _json(["chat", "read", "-s", S1], env)
            assert code == 0 and out.pop("os") == name
            outs.append(out)
        assert outs[0] == outs[1] == outs[2]


@pytest.mark.needs_clipboard
class TestClipboard:
    def _paste(self):
        from cli_anything.claude_desktop.plat import get_backend
        return get_backend(refresh=True).clipboard_get()

    def test_copy_message(self, fake_env):
        code, out = _json(["chat", "copy-message", "9", "-s", S1], fake_env["env"])
        assert code == 0 and self._paste() == "Unicode is intact: café ✓ 日本語"

    def test_copy_code_block(self, fake_env):
        code, out = _json(["chat", "copy-code", "1", "-s", S1], fake_env["env"])
        assert code == 0 and out["data"]["language"] == "python"
        assert self._paste() == 'def hello():\n    return "hello"'

    def test_copy_transcript(self, fake_env):
        code, out = _json(["chat", "copy-transcript", "-s", S1], fake_env["env"])
        pasted = self._paste()
        assert code == 0 and pasted.startswith("# Hello function") and "Unicode check" in pasted
        assert out["data"]["chars"] == len(pasted) or out["data"]["chars"] == len(pasted) + 1


@pytest.mark.real_app
class TestRealApp:
    """Needs the real app. These fail (not skip) when Claude Desktop or its data is missing."""

    def test_app_is_found(self):
        code, out = _json(["app", "info"])
        assert code == 0 and out["data"]["app_installed"] is True, "Claude Desktop is not installed"
        assert out["data"]["data_dir_exists"] and out["data"]["sessions_found"] >= 1
        print(f"\n  App: {out['data']['app_path']} version {out['data']['version']}")

    def test_backend_module(self):
        from cli_anything.claude_desktop.utils.claude_desktop_backend import app_status, find_claude_desktop
        assert find_claude_desktop().exists() and app_status()["installed"]

    def test_real_sessions_listed(self):
        code, out = _json(["sessions", "list", "--all"])
        assert code == 0 and out["data"]["count"] >= 1
        row = out["data"]["sessions"][0]
        assert row["id"].startswith("local_") and row["link"].startswith("claude://")

    def test_real_transcript_parses(self):
        latest = _json(["sessions", "list", "--all", "--limit", "1"])[1]["data"]["sessions"][0]["id"]
        code, out = _json(["chat", "read", "-s", latest, "--max-chars", "200"])
        assert code == 0 and out["data"]["total"] >= 1 and out["data"]["messages"][0]["role"] == "user"

    def test_real_export_is_valid(self, tmp_path):
        latest = _json(["sessions", "list", "--all", "--limit", "1"])[1]["data"]["sessions"][0]["id"]
        zp, md = tmp_path / "real.zip", tmp_path / "real.md"
        assert _json(["sessions", "export", "-s", latest, "-o", str(zp), "--format", "zip"])[0] == 0
        assert zp.read_bytes()[:2] == b"PK"
        with zipfile.ZipFile(zp) as zf:
            assert zf.testzip() is None and any(n.startswith("transcript/") for n in zf.namelist())
        assert _json(["sessions", "export", "-s", latest, "-o", str(md)])[0] == 0
        first_prompt = _json(["chat", "prompts", "-s", latest])[1]["data"]["prompts"][0]["text"][:40]
        assert first_prompt in md.read_text(encoding="utf-8")
        print(f"\n  Zip: {zp} ({zp.stat().st_size:,} bytes)\n  Markdown: {md} ({md.stat().st_size:,} bytes)")

    def test_real_read_commands(self):
        latest = _json(["sessions", "list", "--all", "--limit", "1"])[1]["data"]["sessions"][0]["id"]
        for args in (["sessions", "show"], ["sessions", "status"], ["sessions", "usage"], ["chat", "tools"],
                     ["tasks", "todos"], ["tasks", "background"], ["terminal", "commands"], ["browser", "history"],
                     ["connectors", "list"], ["approvals", "history"], ["chat", "queue"], ["sessions", "lineage"]):
            code, out = _json([*args, "-s", latest])
            assert code == 0 and out["ok"], args
        for args in (["sessions", "projects"], ["sessions", "presets"], ["sessions", "sections"], ["window", "state"],
                     ["notifications", "list"], ["app", "doctor"], ["app", "paths"], ["tasks", "scheduled"]):
            code, out = _json(args)
            assert code == 0 and out["ok"], args

    def test_real_logs(self):
        code, out = _json(["app", "logs", "-n", "5"])
        assert code == 0 and len(out["data"]["lines"]) >= 1

    def test_credentials_never_appear(self):
        blob = json.dumps(_json(["sessions", "list", "--all"])[1]) + json.dumps(_json(["app", "info"])[1])
        assert "oauth" not in blob.lower() and "tokenCache" not in blob


@pytest.mark.real_display
@pytest.mark.real_app
class TestRealDisplay:
    """Sends real key presses to Claude Desktop. Opt in with CLAUDE_DESKTOP_UI_E2E=1."""

    @pytest.fixture(autouse=True)
    def _opt_in(self):
        if os.environ.get("CLAUDE_DESKTOP_UI_E2E") != "1":
            pytest.skip("sends real input to the app window; set CLAUDE_DESKTOP_UI_E2E=1 to run")

    def test_focus_app(self):
        code, out = _json(["app", "focus"])
        assert code == 0 and out["data"]["executed"] is True

    def test_show_shortcuts_panel(self):
        code, out = _json(["shortcuts", "show"])
        assert code == 0 and out["data"]["executed"] is True
        _json(["shortcuts", "press", "stop"])  # Esc closes the panel
