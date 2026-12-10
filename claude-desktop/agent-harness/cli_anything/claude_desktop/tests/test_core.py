"""Unit tests: synthetic data only. No Claude Desktop, no display. Runs on all three OSes."""

from __future__ import annotations

import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from cli_anything.claude_desktop.claude_desktop_cli import cli
from cli_anything.claude_desktop.core import export as export_mod
from cli_anything.claude_desktop.core import dialogs, gitops, project, shortcuts, store, transcript, ui
from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.core.session import Session, _locked_save_json
from cli_anything.claude_desktop.plat import get_backend, make_backend
from cli_anything.claude_desktop.tests.conftest import C1, S1, S2, S3

OSES = ("macos", "windows", "linux")


def run_cli(*args):
    result = CliRunner().invoke(cli, list(args), catch_exceptions=False)
    return result


def run_json(*args):
    result = run_cli("--json", *args)
    return result.exit_code, json.loads(result.output)


# ------------------------------------------------------------------ platform
class TestPlatform:
    @pytest.mark.parametrize("combo,win", [
        ("cmd+n", "ctrl+n"), ("cmd+shift+d", "ctrl+shift+d"), ("cmd+option+1", "alt+1"),
        ("cmd+ctrl+w", "ctrl+alt+w"), ("ctrl+`", "ctrl+`"), ("ctrl+tab", "ctrl+tab"), ("esc", "esc"),
        ("cmd+;", "ctrl+;"), ("cmd+\\", "ctrl+\\"),
    ])
    def test_translate_combo(self, combo, win):
        assert make_backend("macos").translate_combo(combo) == combo
        assert make_backend("windows").translate_combo(combo) == win
        assert make_backend("linux").translate_combo(combo) == win

    def test_primary_modifier(self):
        assert make_backend("macos").primary_modifier == "cmd"
        assert make_backend("windows").primary_modifier == "ctrl"
        assert make_backend("linux").primary_modifier == "ctrl"

    def test_unknown_os_fails_clearly(self):
        with pytest.raises(CliError) as exc:
            make_backend("plan9")
        assert exc.value.code == "unsupported_os" and "plan9" in exc.value.message

    def test_macos_paths(self, monkeypatch):
        monkeypatch.delenv("CLAUDE_DESKTOP_DATA_DIR", raising=False)
        b = make_backend("macos")
        assert b.data_dir_candidates()[0].parts[-3:] == ("Library", "Application Support", "Claude")
        assert b.logs_dir_candidates()[0].parts[-3:] == ("Library", "Logs", "Claude")

    def test_windows_paths_use_appdata(self, monkeypatch, tmp_path):
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        b = make_backend("windows")
        cands = b.data_dir_candidates()
        assert cands[0] == tmp_path / "Roaming" / "Claude"
        assert any("Packages" in str(c) for c in cands)
        assert b.logs_dir_candidates()[0] == tmp_path / "Roaming" / "Claude" / "logs"

    def test_linux_paths_use_xdg(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
        assert make_backend("linux").data_dir_candidates()[0] == tmp_path / "cfg" / "Claude"
        monkeypatch.delenv("XDG_CONFIG_HOME")
        assert make_backend("linux").data_dir_candidates()[0].parts[-2:] == (".config", "Claude")

    def test_env_overrides(self, fake_env):
        b = get_backend()
        assert b.data_dir() == fake_env["data"]
        assert b.claude_home() == fake_env["home"]
        assert b.logs_dir() == fake_env["logs"]

    @pytest.mark.parametrize("name", OSES)
    def test_describe_same_keys_everywhere(self, fake_env, name):
        keys = set(make_backend(name).describe().keys())
        assert keys == set(make_backend("macos").describe().keys())

    def test_linux_wayland_without_x_is_unsupported(self, monkeypatch):
        monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
        monkeypatch.delenv("DISPLAY", raising=False)
        assert "Wayland" in make_backend("linux").ui_unsupported_reason()

    def test_linux_no_display_is_unsupported(self, monkeypatch):
        for k in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_SESSION_TYPE"):
            monkeypatch.delenv(k, raising=False)
        assert "DISPLAY" in make_backend("linux").ui_unsupported_reason()

    def test_linux_x11_supported(self, monkeypatch):
        monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
        monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
        monkeypatch.setenv("DISPLAY", ":0")
        assert make_backend("linux").ui_unsupported_reason() is None

    def test_windows_clipboard_newlines(self):
        b = make_backend("windows")
        assert b.clipboard_encode("a\nb") == "a\r\nb"
        assert b.clipboard_decode("a\r\nb\r\n") == "a\nb"

    def test_linux_is_marked_beta(self):
        assert "beta" in make_backend("linux").official_build_note.lower()

    def test_require_app_error_names_os(self, monkeypatch):
        b = make_backend("linux")
        monkeypatch.setattr(b, "app_install_candidates", lambda: [Path("/nonexistent/claude")])
        with pytest.raises(CliError) as exc:
            b.require_app()
        assert exc.value.code == "app_not_installed" and "Linux" in exc.value.message


# --------------------------------------------------------------------- store
class TestStore:
    def test_list_hides_archived_by_default(self, fake_env):
        assert {r["id"] for r in store.list_sessions()} == {S1, S2}
        assert {r["id"] for r in store.list_sessions(include_archived=True)} == {S1, S2, S3}
        assert [r["id"] for r in store.list_sessions(only_archived=True)] == [S3]

    def test_sort_recency_and_name(self, fake_env):
        assert [r["id"] for r in store.list_sessions()] == [S2, S1]
        assert [r["id"] for r in store.list_sessions(ascending=True)] == [S1, S2]
        assert [r["title"] for r in store.list_sessions(sort="name")] == ["Cleanup build", "Hello function"]

    def test_filter_query_project_status_pinned(self, fake_env):
        assert [r["id"] for r in store.list_sessions(query="hello")] == [S1]
        assert [r["id"] for r in store.list_sessions(project="beta")] == [S2]
        assert [r["id"] for r in store.list_sessions(status="needs_input")] == [S2]
        assert [r["id"] for r in store.list_sessions(pinned=True)] == [S1]
        assert [r["id"] for r in store.list_sessions(status="archived", include_archived=True)] == [S3]

    def test_bad_filters_fail(self, fake_env):
        for kwargs in ({"status": "nope"}, {"sort": "nope"}):
            with pytest.raises(CliError):
                store.list_sessions(**kwargs)
        with pytest.raises(CliError):
            store.group_sessions([], "nope")

    def test_group_by_project(self, fake_env):
        groups = store.group_sessions(store.list_sessions(include_archived=True), "project")
        assert set(groups) == {"alpha", "beta"} and len(groups["alpha"]) == 2

    def test_find_record_forms(self, fake_env):
        assert store.find_record(S1)["sessionId"] == S1
        assert store.find_record("11111111")["sessionId"] == S1
        assert store.find_record("Cleanup")["sessionId"] == S2
        assert store.find_record("latest")["sessionId"] == S2
        assert store.find_record(C1)["sessionId"] == S1

    def test_find_record_errors(self, fake_env):
        with pytest.raises(CliError) as exc:
            store.find_record("zzzz-not-there")
        assert exc.value.code == "session_not_found"
        with pytest.raises(CliError) as exc:
            store.find_record("o")  # matches several titles
        assert exc.value.code == "ambiguous_session"

    def test_status_values(self, fake_env):
        by_id = {r["id"]: r for r in store.list_sessions(include_archived=True)}
        assert by_id[S1]["status"] == "idle" and by_id[S2]["status"] == "needs_input" and by_id[S3]["status"] == "archived"
        assert by_id[S2]["live"] and by_id[S2]["pid"] == 4242 and not by_id[S1]["live"]

    def test_working_status_from_process(self, fake_env):
        rec = dict(store.find_record(S1), postTurnSummary={})
        assert store._status(rec, {"status": "busy"}) == "working"
        assert store._status(rec, {"status": "busy"}, pending_tool=True) == "needs_input"
        assert store._status(dict(rec, interruptedAwaitingPerson={"x": 1}), None) == "needs_input"

    def test_detail_and_link(self, fake_env):
        d = store.session_detail(store.find_record(S1))
        assert d["link"] == f"claude://claude.ai/epitaxy/{S1}"
        assert d["transcripts"] and d["transcripts"][0].endswith(f"{C1}.jsonl")
        assert d["connectors"] == [{"name": "Docs", "url": "https://example.com/mcp", "tools": 2}]

    def test_prefs_presets_sections_window(self, fake_env):
        assert store.pinned_ids() == [S1]
        assert store.presets()[0]["name"] == "alpha"
        assert store.sections()[0]["id"] == "pinned"
        assert store.window_state()["bounds"]["width"] == 1200
        assert store.scheduled_tasks()[0]["name"] == "Nightly"
        assert store.deleted_ids() == ["dddddddd-0000-4000-8000-00000000000d"]

    def test_credential_file_is_refused(self, fake_env):
        with pytest.raises(CliError) as exc:
            store.read_json(fake_env["data"] / "config.json")
        assert exc.value.code == "forbidden_file"

    def test_no_data_folder(self, fake_env, monkeypatch, tmp_path):
        monkeypatch.setenv("CLAUDE_DESKTOP_DATA_DIR", str(tmp_path / "missing"))
        with pytest.raises(CliError) as exc:
            store.list_sessions()
        assert exc.value.code == "no_session_data"

    def test_iso(self):
        assert store.iso(0) is None and store.iso(1767261600000) == "2026-01-01T10:00:00Z"


# ---------------------------------------------------------------- transcript
@pytest.fixture()
def conv(fake_env):
    return transcript.Conversation(transcript.read_records(store.session_transcripts(store.find_record(S1))))


class TestTranscript:
    def test_order_and_roles(self, conv):
        
        assert [m["role"] for m in conv.messages] == ["user", "assistant", "user", "assistant", "assistant", "assistant", "assistant", "user", "assistant"]
        assert [m["index"] for m in conv.messages] == list(range(1, 10))
        assert [m["turn"] for m in conv.messages] == [1, 1, 2, 2, 2, 2, 2, 3, 3]

    def test_split_assistant_records_are_merged(self, conv):
        first = conv.messages[1]
        assert first["thinking"] == ["Simple function."] and first["text"].startswith("Here it is:")
        assert first["uuids"] == ["a1", "a1b"]

    def test_sidechain_and_half_line_ignored(self, conv):
        assert all("sidechain text" not in m["text"] for m in conv.messages)

    def test_tool_results_linked(self, conv):
        bash = conv.tool_call(2)
        assert bash["name"] == "Bash" and bash["result"] == "3 passed in 0.01s" and bash["done"]
        assert bash["decision"]["source"] == "user_temporary"
        assert conv.tool_call("t4")["input"]["url"] == "https://example.com/docs"

    def test_message_refs(self, conv):
        assert conv.message("last")["index"] == 9 and conv.message(-1)["index"] == 9
        assert conv.message("last-user")["text"].startswith("Unicode")
        assert conv.message("u2")["index"] == 3 and conv.message("a1b")["index"] == 2
        for bad in (0, 99, "nope"):
            with pytest.raises(CliError):
                conv.message(bad)
        with pytest.raises(CliError):
            conv.tool_call(99)

    def test_code_blocks(self, conv):
        blocks = conv.code_blocks()
        assert [b["language"] for b in blocks] == ["python", "bash"]
        assert blocks[0]["code"] == 'def hello():\n    return "hello"'
        assert conv.code_blocks(conv.message(2))[0]["message_index"] == 2

    def test_search(self, conv):
        assert [h["message_index"] for h in conv.search("docs page")] == [3, 7]
        assert conv.search("PYTEST -Q", include_tools=True)
        assert conv.search(r"caf.", regex=True)
        with pytest.raises(CliError):
            conv.search("(", regex=True)

    def test_queue(self, conv):
        q = conv.queue()
        assert [w["content"] for w in q["waiting"]] == ["queued while busy"] and len(q["history"]) == 3

    def test_todos_follow_advance(self, conv):
        t = conv.todos()
        assert [i["status"] for i in t["items"]] == ["completed", "in_progress"] and t["done"] == 1 and t["total"] == 2

    def test_usage(self, conv):
        u = conv.usage()
        assert u["cost_usd"] == 0.42 and u["tokens"]["input"] == 30 and u["context_tokens"] == 110

    def test_commands_browser_checkpoints_titles(self, conv):
        assert conv.commands()[0]["command"] == "pytest -q" and conv.commands()[0]["output"] == "3 passed in 0.01s"
        assert conv.browser()[0]["url"] == "https://example.com/docs" and conv.browser()[0]["action"] == "navigate"
        assert conv.checkpoints() == [{"message_id": "u2", "files": 1, "at": "2026-01-01T10:00:10Z"}]
        assert conv.titles() == ["Hello function"]
        assert conv.plan() is None

    def test_pending_tool_calls(self, fake_env):
        c = transcript.Conversation(transcript.read_records(store.session_transcripts(store.find_record(S2))))
        assert [p["name"] for p in c.pending_tool_calls()] == ["Bash"]
        assert c.pending_tool_calls()[0]["input"]["command"] == "rm -rf build"

    def test_empty_transcript(self, fake_env):
        c = transcript.Conversation(transcript.read_records(store.session_transcripts(store.find_record(S3))))
        assert c.messages == [] and c.todos()["total"] == 0
        with pytest.raises(CliError):
            c.message("last")

    def test_public_shapes(self, conv):
        m = transcript.public_message(conv.message(2), thinking=True, max_chars=5)
        assert m["text"] == "Here " and m["truncated"] and m["thinking"] == ["Simple function."]
        assert set(transcript.public_tool(conv.tool_call(2), full=True)) >= {"input", "result", "decision", "summary"}
        assert transcript.tool_summary(conv.tool_call(2)) == "Run the test suite"

    def test_markdown_has_every_prompt_in_order(self, conv):
        md = transcript.render_markdown(conv, "T")
        pos = [md.index(p) for p in ("Write a hello function", "Run the tests", "Unicode check")]
        assert pos == sorted(pos) and "Tool `Bash` (done)" in md and "café ✓ 日本語" in md


# ----------------------------------------------------------------------- git
@pytest.fixture()
def repo(fake_env):
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    cwd = fake_env["proj_a"]
    def g(*a):
        subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
    g("init", "-q", "-b", "main")
    g("config", "user.email", "t@example.com")
    g("config", "user.name", "T")
    g("config", "core.autocrlf", "false")
    g("add", "-A")
    g("commit", "-q", "-m", "init")
    return cwd


class TestGit:
    def test_clean_status(self, repo):
        s = gitops.status(repo)
        assert s["branch"] == "main" and s["clean"] and gitops.changed_files(repo) == []

    def test_changes_and_diff(self, repo):
        (repo / "a.py").write_text("def hello():\n    return 'hi there'\n", encoding="utf-8")
        (repo / "new.txt").write_text("one\ntwo\n", encoding="utf-8")
        files = {f["path"]: f for f in gitops.changed_files(repo, "uncommitted")}
        assert files["a.py"]["added"] == 1 and files["a.py"]["removed"] == 1
        assert files["new.txt"]["untracked"] and files["new.txt"]["added"] == 2
        d = gitops.diff(repo, "uncommitted")
        assert "+    return 'hi there'" in d and "-    return 'hello'" in d and "+two" in d
        assert "new.txt" not in gitops.diff(repo, "uncommitted", path="a.py")
        assert not gitops.status(repo)["clean"]

    def test_discard_keeps_untracked(self, repo):
        (repo / "a.py").write_text("changed\n", encoding="utf-8")
        (repo / "new.txt").write_text("x\n", encoding="utf-8")
        assert gitops.discard(repo, ["a.py", "new.txt"]) == ["a.py"]
        assert "hello" in (repo / "a.py").read_text(encoding="utf-8") and (repo / "new.txt").exists()

    def test_commit_log_branches(self, repo):
        with pytest.raises(CliError) as exc:
            gitops.commit(repo, "nothing", add_all=True)
        assert exc.value.code == "nothing_to_commit"
        (repo / "c.txt").write_text("c\n", encoding="utf-8")
        out = gitops.commit(repo, "add c", add_all=True)
        assert len(out["sha"]) == 40 and gitops.log(repo, 1)[0]["subject"] == "add c"
        assert gitops.branches(repo) == {"current": "main", "branches": ["main"]}
        assert gitops.worktrees(repo)[0]["branch"] == "main"
        assert "c.txt" in gitops.diff(repo, out["sha"])

    def test_not_a_repo(self, fake_env):
        if not shutil.which("git"):
            pytest.skip("git is not installed")
        with pytest.raises(CliError) as exc:
            gitops.status(fake_env["proj_b"])
        assert exc.value.code == "not_a_git_repo"

    def test_missing_folder(self, tmp_path):
        with pytest.raises(CliError):
            gitops.git(tmp_path / "gone", "status")


# -------------------------------------------------------------------- export
class TestExport:
    def test_markdown_text_json(self, fake_env, tmp_path):
        rec = store.find_record(S1)
        md = export_mod.export(rec, tmp_path / "t.md", "markdown")
        assert md["file_size"] > 100 and md["messages"] == 9
        raw = (tmp_path / "t.md").read_bytes()
        assert b"\r\n" not in raw and "café".encode("utf-8") in raw
        export_mod.export(rec, tmp_path / "t.txt", "text")
        assert (tmp_path / "t.txt").read_text(encoding="utf-8").startswith("You:\nWrite a hello function")
        export_mod.export(rec, tmp_path / "t.json", "json")
        data = json.loads((tmp_path / "t.json").read_text(encoding="utf-8"))
        assert len(data["messages"]) == 9 and data["session"]["id"] == S1

    def test_zip_structure(self, fake_env, tmp_path):
        out = export_mod.export(store.find_record(S1), tmp_path, "zip")
        assert Path(out["output"]).read_bytes()[:2] == b"PK"
        with zipfile.ZipFile(out["output"]) as zf:
            assert "session.json" in zf.namelist() and f"transcript/{C1}.jsonl" in zf.namelist()
            assert json.loads(zf.read("session.json"))["sessionId"] == S1

    def test_refuses_overwrite_and_bad_format(self, fake_env, tmp_path):
        rec = store.find_record(S1)
        export_mod.export(rec, tmp_path / "x.md")
        with pytest.raises(CliError) as exc:
            export_mod.export(rec, tmp_path / "x.md")
        assert exc.value.code == "file_exists"
        export_mod.export(rec, tmp_path / "x.md", overwrite=True)
        with pytest.raises(CliError):
            export_mod.export(rec, tmp_path / "y.pdf", "pdf")


# --------------------------------------------------------------- CLI state
class TestSessionState:
    def test_use_undo_redo_persist(self, fake_env):
        s = Session()
        s.use("a"); s.use("b"); s.use("b")
        assert Session().current == "b" and len(Session().undo_stack) == 2
        assert s.undo() == "a" and s.undo() is None and s.undo() is None
        assert s.redo() == "a" and s.redo() == "b" and s.redo() == "b"
        assert s.path.parent == fake_env["state"]

    def test_locked_save_overwrites_cleanly(self, tmp_path):
        p = tmp_path / "d" / "s.json"
        _locked_save_json(p, {"a": "x" * 100})
        _locked_save_json(p, {"a": 1})
        assert json.loads(p.read_text(encoding="utf-8")) == {"a": 1}


# ------------------------------------------------------------------- project
class TestProject:
    def test_list_projects(self, fake_env):
        rows = {p["name"]: p for p in project.list_projects()}
        assert rows["alpha"]["sessions"] == 2 and rows["alpha"]["archived"] == 1 and rows["beta"]["exists"]

    def test_file_tree_uses_forward_slashes(self, fake_env):
        paths = [e["path"] for e in project.file_tree(fake_env["proj_a"], depth=3)]
        assert "sub/b.txt" in paths and ".claude/launch.json" in paths and paths.index("sub") < paths.index("a.py")
        assert "sub/b.txt" not in [e["path"] for e in project.file_tree(fake_env["proj_a"], depth=1)]

    def test_resolve_in_blocks_escape(self, fake_env):
        assert project.resolve_in(fake_env["proj_a"], "sub/b.txt").name == "b.txt"
        with pytest.raises(CliError) as exc:
            project.resolve_in(fake_env["proj_a"], "../beta")
        assert exc.value.code == "outside_project"
        with pytest.raises(CliError):
            project.resolve_in(fake_env["proj_a"], "nope.txt")

    def test_info_and_launch(self, fake_env):
        info = project.info(fake_env["proj_a"])
        assert info["dev_servers"] == ["web"] and info["has_claude_md"] and not info["is_git_repo"]
        (fake_env["proj_a"] / ".claude" / "launch.json").write_text("{bad", encoding="utf-8")
        with pytest.raises(CliError):
            project.read_launch(fake_env["proj_a"])


# ------------------------------------------------------------------------ ui
class FakeBackend:
    def __init__(self, base):
        self.base, self.calls = base, []
        self.name, self.display_name, self.ui_permission_note = base.name, base.display_name, ""
    def translate_combo(self, c): return self.base.translate_combo(c)
    def __getattr__(self, name): return getattr(self.base, name)  # everything not faked comes from the real backend
    def failsafe_tripped(self): return False
    def require_app(self): self.calls.append(("require_app",))
    granted, front, role, page_url = True, True, "AXTextArea", "https://claude.ai/epitaxy"
    def focused_role(self): return self.role
    page_urls = None
    def focused_context(self):
        urls = self.page_urls if self.page_urls is not None else ([self.page_url] if self.page_url else [])
        return {"role": self.role, "page_url": urls[-1] if urls else None, "page_urls": urls}
    def ui_unsupported_reason(self): return None
    def ui_permission_status(self): return {"granted": self.granted, "detail": "fake"}
    def frontmost_is_claude(self): return self.front
    def send_keys(self, combo): self.calls.append(("keys", combo))
    def paste_text(self, text): self.calls.append(("paste", text))
    def open_url(self, url): self.calls.append(("url", url))
    def focus_app(self): self.calls.append(("focus",))


class TestUI:
    @pytest.mark.parametrize("name,combo", [("macos", "cmd+;"), ("windows", "ctrl+;"), ("linux", "ctrl+;")])
    def test_dry_run_translates_per_os(self, fake_env, force_os, name, combo):
        force_os(name)
        out = ui.perform("side-chat open", ui.open_session_steps(S1) + [ui.shortcut("side-chat")], dry_run=True)
        assert out["executed"] is False and out["os"] == name
        assert out["steps"][0] == {"do": "open_link", "url": f"claude://claude.ai/epitaxy/{S1}"}
        assert out["steps"][-1] == {"do": "keys", "combo": combo}

    def test_dry_run_env(self, fake_env, monkeypatch):
        monkeypatch.setenv("CLI_ANYTHING_CLAUDE_DESKTOP_DRY_RUN", "1")
        assert ui.perform("x", [("focus",)])["dry_run"] is True

    def test_execution_order_against_fake_backend(self, fake_env, monkeypatch):
        fake = FakeBackend(make_backend("windows"))
        monkeypatch.setattr(ui, "get_backend", lambda: fake)
        out = ui.perform("chat send", [("link", "claude://x"), ("paste", "hello"), ("keys", "enter"), ("keys", "cmd+shift+d")])
        assert out["executed"] is True
        assert fake.calls == [("require_app",), ("url", "claude://x"), ("paste", "hello"), ("keys", "enter"), ("keys", "ctrl+shift+d")]

    def test_refuses_when_ui_unsupported(self, fake_env, monkeypatch):
        fake = FakeBackend(make_backend("linux"))
        fake.ui_unsupported_reason = lambda: "Wayland blocks synthetic input"
        monkeypatch.setattr(ui, "get_backend", lambda: fake)
        with pytest.raises(CliError) as exc:
            ui.perform("chat stop", [("keys", "esc")])
        assert exc.value.code == "ui_unsupported" and "Linux" in exc.value.message and "Wayland" in exc.value.message
        assert ("keys", "esc") not in fake.calls

    def test_unknown_step_and_shortcut(self, fake_env):
        with pytest.raises(CliError):
            ui.perform("x", [("teleport",)], dry_run=True)
        with pytest.raises(CliError):
            shortcuts.combo_for("nope")

    def test_shortcut_table(self, fake_env, force_os):
        force_os("windows")
        rows = {r["name"]: r for r in shortcuts.table()}
        assert rows["new-session"]["this_os"] == "ctrl+n" and rows["new-session"]["macos"] == "cmd+n"
        assert rows["environment-3"]["this_os"] == "alt+3" and rows["toggle-terminal"]["this_os"] == "ctrl+`"


# ----------------------------------------------------------------------- CLI
def all_commands():
    out = []
    def walk(group, path):
        for name, c in group.commands.items():
            if isinstance(c, click.Group):
                walk(c, path + [name])
            else:
                out.append((path + [name], c))
    walk(cli, [])
    return out


class TestCLI:
    def test_every_command_has_help_and_json(self):
        cmds = all_commands()
        assert len(cmds) >= 120
        for path, c in cmds:
            assert any(p.name == "as_json" for p in c.params), f"{' '.join(path)} lacks --json"
            assert (c.help or "").strip(), f"{' '.join(path)} lacks help text"
            res = run_cli(*path, "--help")
            assert res.exit_code == 0 and "--json" in res.output, path

    def test_group_per_area(self):
        assert set(cli.commands) >= {"sessions", "chat", "side-chat", "approvals", "changes", "terminal", "browser",
                                     "git", "tasks", "shortcuts", "files", "connectors", "notifications", "window",
                                     "project", "app", "repl"}

    def test_ui_commands_are_tagged(self):
        tagged = {" ".join(p) for p, c in all_commands() if (c.help or "").startswith("[UI automation]")}
        assert {"chat send", "chat stop", "side-chat open", "sessions new", "changes pane", "browser pane", "terminal pane"} <= tagged

    def test_json_envelope(self, fake_env):
        code, out = run_json("sessions", "list")
        assert code == 0 and out["ok"] is True and out["command"] == "sessions list" and out["data"]["count"] == 2
        code, out = run_json("sessions", "show", "-s", "nope-nope")
        assert code == 1 and out["ok"] is False and out["error"]["code"] == "session_not_found" and out["error"]["os"]

    def test_json_flag_after_command(self, fake_env):
        res = run_cli("chat", "read", "-s", S1, "--json")
        assert json.loads(res.output)["data"]["total"] == 9

    def test_no_session_selected(self, fake_env):
        code, out = run_json("chat", "read")
        assert code == 1 and out["error"]["code"] == "no_session_selected"

    def test_use_then_default_session(self, fake_env):
        assert run_json("sessions", "use", "Hello")[1]["data"]["current"] == S1
        assert run_json("chat", "read")[1]["data"]["total"] == 9
        assert run_json("sessions", "current")[1]["data"]["current"] == S1

    def test_scrolling(self, fake_env):
        full = run_json("chat", "read", "-s", S1)[1]["data"]["messages"]
        page1 = run_json("chat", "read", "-s", S1, "--limit", "4")[1]["data"]["messages"]
        page2 = run_json("chat", "read", "-s", S1, "--offset", "4")[1]["data"]["messages"]
        assert [m["index"] for m in page1 + page2] == [m["index"] for m in full] == list(range(1, 10))
        rev = run_json("chat", "read", "-s", S1, "--reverse")[1]["data"]["messages"]
        assert [m["index"] for m in rev] == list(range(9, 0, -1))
        assert [m["index"] for m in run_json("chat", "read", "-s", S1, "--tail", "2")[1]["data"]["messages"]] == [8, 9]

    def test_turns(self, fake_env):
        turns = run_json("chat", "turns", "-s", S1)[1]["data"]["turns"]
        assert [t["prompt"][:5] for t in turns] == ["Write", "Run t", "Unico"]
        assert turns[1]["tool_calls"] == 4 and "Tests pass" in turns[1]["reply"] and turns[2]["finished"]

    def test_verbose_view_expands_tools(self, fake_env):
        normal = run_json("chat", "show", "5", "-s", S1, "--view", "normal")[1]["data"]
        verbose = run_json("chat", "show", "5", "-s", S1)[1]["data"]
        assert "result" not in normal["tool_calls"][0] and verbose["tool_calls"][0]["result"] == "3 passed in 0.01s"

    def test_not_automatable_commands_fail_clearly(self, fake_env):
        na = [(p, c) for p, c in all_commands() if (c.help or "").startswith("[not automatable]")]
        assert len(na) >= 30
        for path, _ in na:
            code, out = run_json(*path, "-s", S1)
            assert code == 3 and out["error"]["code"] == "not_automatable" and out["error"]["hint"], path

    def test_human_only_commands_fail_clearly(self, fake_env):
        for path in (["approvals", "approve"], ["approvals", "always-allow"], ["changes", "accept"]):
            code, out = run_json(*path, "-s", S1)
            assert code == 4 and out["error"]["code"] == "human_decision_required"
        code, out = run_json("chat", "permission-mode", "-s", S1, "--item", "5")
        assert code == 4

    def test_confirmation_gates(self, fake_env):
        for args in (["git", "push"], ["git", "pr-create", "--title", "x"], ["changes", "discard", "a.py"]):
            code, out = run_json(*args, "-s", S1)
            assert code == 2 and out["error"]["code"] == "confirmation_required", args

    def test_ui_command_dry_run(self, fake_env):
        code, out = run_json("--dry-run", "chat", "send", "-s", S1, "hello world")
        assert code == 0 and out["data"]["executed"] is False
        assert [s["do"] for s in out["data"]["steps"]] == ["open_link", "wait", "check_no_dialog", "keys", "wait", "check_text_focus", "check_composer_empty", "paste", "wait",
                                                         "check_paste", "check_text_focus", "keys"]
        code, out = run_json("--dry-run", "sessions", "new", "--prompt", "hi", "--environment", "2")
        assert code == 0 and {"do": "paste", "text": "hi"} in out["data"]["steps"]
        assert run_json("sessions", "new", "--worktree")[0] == 3
        assert run_json("--dry-run", "side-chat", "ask", "-s", S1, "why?")[1]["data"]["steps"][-1]["do"] == "keys"

    def test_approvals_list_and_show(self, fake_env):
        code, out = run_json("approvals", "list")
        assert code == 0 and out["data"]["count"] == 1
        p = out["data"]["pending"][0]
        assert p["session"] == S2 and p["input"]["command"] == "rm -rf build" and p["waiting_seconds"] > 60
        assert run_json("approvals", "show", "-s", S2)[1]["data"]["name"] == "Bash"
        hist = run_json("approvals", "history", "-s", S1)[1]["data"]["decisions"]
        assert hist[1]["source"] == "user_temporary" and hist[1]["reason"] == "once"
        assert run_json("sessions", "status", "-s", S2)[1]["data"]["status"] == "needs_input"

    def test_read_only_groups(self, fake_env):
        assert run_json("terminal", "commands", "-s", S1)[1]["data"]["commands"][0]["command"] == "pytest -q"
        assert run_json("terminal", "output", "-s", S1)[1]["data"]["output"] == "3 passed in 0.01s"
        assert run_json("browser", "history", "-s", S1, "--urls")[1]["data"]["actions"][0]["url"] == "https://example.com/docs"
        assert run_json("browser", "console", "--level", "error")[1]["data"]["lines"] == ["2026-01-01 10:00:03 [error] boom"]
        assert run_json("browser", "dev-servers", "-s", S1)[1]["data"]["configurations"][0]["port"] == 3000
        assert run_json("tasks", "todos", "-s", S1)[1]["data"]["done"] == 1
        assert run_json("tasks", "scheduled")[1]["data"]["count"] == 1
        assert run_json("connectors", "list", "-s", S1)[1]["data"]["servers_called"] == {"ccd_turn": 2, "Claude_Browser": 1}
        assert run_json("notifications", "list")[1]["data"]["notifications"][0]["id"] == S2
        assert run_json("chat", "queue", "-s", S1)[1]["data"]["waiting"][0]["content"] == "queued while busy"
        assert run_json("chat", "find", "docs", "-s", S1)[1]["data"]["count"] == 2
        assert run_json("sessions", "search", "hello function")[1]["data"]["sessions"][0]["id"] == S1
        assert run_json("sessions", "lineage", "-s", S1)[1]["data"]["children"][0]["id"] == S3
        assert run_json("files", "tree", "-s", S1)[1]["data"]["count"] >= 4
        assert run_json("files", "read", "a.py", "-s", S1)[1]["data"]["content"].startswith("def hello")
        assert run_json("files", "read", "../../x", "-s", S1)[0] == 1
        assert run_json("project", "instructions", "-s", S1)[1]["data"]["content"].startswith("# Rules")
        assert run_json("app", "logs", "--grep", "warn")[1]["data"]["lines"] == ["2026-01-01 10:00:01 [warn] slow"]
        assert run_json("app", "logs", "--file", "nope.log")[1]["error"]["code"] == "log_not_found"
        assert run_json("shortcuts", "list", "--area", "browser")[1]["data"]["count"] == 2
        assert run_json("window", "state")[1]["data"]["last_primary_session"] == S1
        assert run_json("sessions", "usage", "-s", S1)[1]["data"]["cost_usd"] == 0.42

    def test_same_json_shape_on_every_os(self, fake_env, force_os):
        def shape(v):
            if isinstance(v, dict):
                return {k: shape(x) for k, x in sorted(v.items())}
            if isinstance(v, list):
                return [shape(v[0])] if v else []
            return type(v).__name__
        calls = (["sessions", "list"], ["sessions", "show", "-s", S1], ["chat", "read", "-s", S1], ["chat", "turns", "-s", S1],
                 ["approvals", "list"], ["tasks", "todos", "-s", S1], ["app", "paths"], ["shortcuts", "list"],
                 ["--dry-run", "chat", "send", "-s", S1, "x"], ["sessions", "pin", "-s", S1], ["files", "tree", "-s", S1])
        shapes = {}
        for name in OSES:
            force_os(name)
            for args in calls:
                code, out = run_json(*args)
                assert out["os"] == name
                out.pop("os")
                if "error" in out:
                    out["error"].pop("os")
                shapes.setdefault(" ".join(args), []).append((code, json.dumps(shape(out), sort_keys=True)))
        for key, seen in shapes.items():
            assert len(set(seen)) == 1, f"shape differs across OSes for: {key}"

    def test_ui_command_on_wayland_names_os_and_reason(self, fake_env, force_os, monkeypatch):
        b = force_os("linux")
        monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
        monkeypatch.delenv("DISPLAY", raising=False)
        monkeypatch.setattr(type(b), "require_app", lambda self: Path("/usr/bin/claude-desktop"))
        code, out = run_json("chat", "stop", "-s", S1)
        assert code == 1 and out["error"]["code"] == "ui_unsupported" and out["error"]["os"] == "linux"
        assert "Wayland" in out["error"]["message"]

    def test_app_missing_error_names_os(self, fake_env, force_os, monkeypatch):
        b = force_os("linux")
        monkeypatch.setattr(type(b), "app_install_candidates", lambda self: [Path("/nonexistent/claude")])
        code, out = run_json("app", "launch")
        assert code == 1 and out["error"]["code"] == "app_not_installed" and "Linux" in out["error"]["message"]
        info = run_json("app", "info")[1]["data"]
        assert info["app_installed"] is False and "beta" in info["official_build_note"].lower()

    def test_human_output_is_text(self, fake_env):
        res = run_cli("sessions", "list")
        assert res.exit_code == 0 and "Hello function" in res.output and not res.output.lstrip().startswith("{")


def test_prompt_from_another_session_is_a_turn():
    """A message another session sent is stored as a meta record with origin.kind == 'peer'."""
    import json
    from cli_anything.claude_desktop.core.transcript import Conversation
    recs = [
        {"type": "user", "uuid": "u1", "message": {"role": "user", "content": "first"}},
        {"type": "assistant", "uuid": "a1", "message": {"id": "m1", "role": "assistant", "content": [{"type": "text", "text": "one"}]}},
        {"type": "user", "uuid": "u2", "isMeta": True, "origin": {"kind": "peer", "from": "local_x", "body": "second"},
         "message": {"role": "user", "content": "Another Claude session sent a message:\n<cross-session-message>second</cross-session-message>"}},
        {"type": "assistant", "uuid": "a2", "message": {"id": "m2", "role": "assistant", "content": [{"type": "text", "text": "two"}]}},
        {"type": "user", "uuid": "u3", "isMeta": True, "message": {"role": "user", "content": "hidden note"}},
    ]
    conv = Conversation(recs)
    users = [m for m in conv.messages if m["role"] == "user"]
    assert [m["text"] for m in users] == ["first", "second"] and users[1]["origin"] == "peer"


def test_diff_outside_a_repo_is_a_clear_error(tmp_path):
    from cli_anything.claude_desktop.core import gitops
    from cli_anything.claude_desktop.core.errors import CliError
    if not __import__("shutil").which("git"):
        pytest.skip("git is not installed")
    with pytest.raises(CliError) as err:
        gitops.changed_files(tmp_path, "uncommitted")
    assert err.value.code == "not_a_git_repo"


# ------------------------------------------------- fixes from the v1.0.0 review
import sys
import time
import types

from cli_anything.claude_desktop import claude_desktop_cli as cli_mod
from cli_anything.claude_desktop.plat import base as plat_base


def _fake_backend(monkeypatch, **attrs):
    fb = FakeBackend(make_backend("macos"))
    for k, v in attrs.items():
        setattr(fb, k, v)
    monkeypatch.setattr(ui, "get_backend", lambda: fb)
    monkeypatch.setattr(ui.time, "sleep", lambda s: None)
    return fb


class TestUISafety:
    def test_missing_permission_sends_nothing(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch, granted=False)
        with pytest.raises(CliError) as err:
            ui.perform("chat send", ui.open_session_steps(S1) + [("paste", "hi"), ui.shortcut("send")])
        assert err.value.code == "ui_permission_missing"
        assert not [c for c in fb.calls if c[0] in ("keys", "paste", "url")]

    def test_other_app_in_front_sends_no_keys(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch, front=False)
        with pytest.raises(CliError) as err:
            ui.perform("chat send", ui.open_session_steps(S1) + [("paste", "hi"), ui.shortcut("send")])
        assert err.value.code == "app_not_frontmost"
        assert not [c for c in fb.calls if c[0] in ("keys", "paste")]

    def test_result_reports_checks_and_is_not_marked_verified(self, fake_env, monkeypatch):
        _fake_backend(monkeypatch)
        out = ui.perform("sessions new", [("focus",), ui.shortcut("new-session")])
        assert out["executed"] is True and out["verified"] is None
        assert out["checks"] == {"input_permission": True, "claude_was_frontmost": True}

    def test_failsafe_becomes_a_coded_error(self, monkeypatch):
        class FailSafeException(Exception):
            pass

        class Gui:
            def hotkey(self, *keys):
                raise FailSafeException("corner")

        b = make_backend("linux")
        monkeypatch.setattr(type(b), "_pyautogui", lambda self: Gui())
        with pytest.raises(CliError) as err:
            b.send_keys("ctrl+v")
        assert err.value.code == "ui_failsafe" and "corner" in err.value.message

    def test_macos_sends_modifier_as_event_flags(self, monkeypatch):
        """cmd+v must be one 'v' key event carrying the Command flag, not two separate key presses."""
        posted = []
        quartz = types.SimpleNamespace(
            kCGEventFlagMaskCommand=1 << 20, kCGEventFlagMaskShift=1 << 17, kCGEventFlagMaskAlternate=1 << 19,
            kCGEventFlagMaskControl=1 << 18, kCGEventSourceStateHIDSystemState=1, kCGHIDEventTap=0,
            CGEventSourceCreate=lambda state: "src",
            CGEventCreateKeyboardEvent=lambda src, code, down: {"code": code, "down": down, "flags": 0},
            CGEventSetFlags=lambda ev, flags: ev.__setitem__("flags", flags),
            CGEventPost=lambda tap, ev: posted.append(dict(ev)))
        osx = types.ModuleType("pyautogui._pyautogui_osx")
        osx.keyboardMapping = {"v": 9, "enter": 36, "d": 2}
        pkg = types.ModuleType("pyautogui")
        pkg._pyautogui_osx = osx
        monkeypatch.setitem(sys.modules, "Quartz", quartz)
        monkeypatch.setitem(sys.modules, "pyautogui", pkg)
        monkeypatch.setitem(sys.modules, "pyautogui._pyautogui_osx", osx)
        b = make_backend("macos")
        checked = []
        monkeypatch.setattr(type(b), "_pyautogui", lambda self: types.SimpleNamespace(failSafeCheck=lambda: checked.append(1)))
        monkeypatch.setattr("cli_anything.claude_desktop.plat.macos.time.sleep", lambda s: None)
        b.send_keys("cmd+v")
        assert posted == [{"code": 9, "down": True, "flags": 1 << 20}, {"code": 9, "down": False, "flags": 1 << 20}]
        assert checked == [1]
        posted.clear()
        b.send_keys("cmd+shift+d")
        assert posted[0] == {"code": 2, "down": True, "flags": (1 << 20) | (1 << 17)}
        posted.clear()
        b.send_keys("enter")
        assert posted[0] == {"code": 36, "down": True, "flags": 0}
        with pytest.raises(CliError) as err:
            b.send_keys("cmd+nosuchkey")
        assert err.value.code == "unknown_key"


def _append(session_id, *records):
    path = store.session_transcripts(store.find_record(session_id))[-1]
    with open(path, "a", encoding="utf-8") as fh:
        for r in records:
            fh.write("\n" + json.dumps(r) + "\n")


def _user(text, uid):
    return {"type": "user", "uuid": uid, "timestamp": "2026-01-02T10:00:00Z", "message": {"role": "user", "content": text}}


def _assistant(text, uid):
    return {"type": "assistant", "uuid": uid, "timestamp": "2026-01-02T10:00:05Z",
            "message": {"id": "m-" + uid, "role": "assistant", "stop_reason": "end_turn",
                        "content": [{"type": "text", "text": text}]}}


class TestSendVerification:
    def _sent(self, monkeypatch, *records):
        def fake_ui(action, steps, session_id="__current__"):
            _append(S1, *records)
            return {"action": action, "executed": True, "dry_run": False, "steps": [], "verified": None}
        monkeypatch.setattr(cli_mod, "_ui", fake_ui)

    def test_wrong_text_recorded_is_an_error(self, fake_env, monkeypatch):
        """The review's live failure: cmd+v arrived as 'v' and the CLI reported success."""
        self._sent(monkeypatch, _user("v", "u-wrong"), _assistant("That looks like a stray keystroke.", "a-wrong"))
        code, out = run_json("chat", "send", "-s", S1, "Reply with CLI-PONG", "--wait", "1", "--verify-timeout", "0")
        assert code == 1 and out["ok"] is False and out["error"]["code"] == "prompt_not_delivered"
        assert out["error"]["details"]["recorded_instead"] == ["v"]

    def test_nothing_recorded_is_an_error(self, fake_env, monkeypatch):
        self._sent(monkeypatch)
        code, out = run_json("chat", "send", "-s", S1, "hello there", "--verify-timeout", "0")
        assert code == 1 and out["error"]["code"] == "prompt_not_delivered"

    def test_exact_prompt_and_reply(self, fake_env, monkeypatch):
        self._sent(monkeypatch, _user("Reply with CLI-PONG", "u-ok"), _assistant("CLI-PONG", "a-ok"))
        code, out = run_json("chat", "send", "-s", S1, "Reply with CLI-PONG", "--wait", "1")
        assert code == 0 and out["data"]["verified"] is True and out["data"]["delivered"] == "recorded"
        assert out["data"]["reply"]["text"] == "CLI-PONG"

    def test_timeout_is_exit_5_not_success(self, fake_env, monkeypatch):
        self._sent(monkeypatch, _user("slow prompt", "u-slow"))
        monkeypatch.setattr(store.time, "sleep", lambda s: None)
        code, out = run_json("chat", "send", "-s", S1, "slow prompt", "--wait", "0.01")
        assert code == 5 and out["error"]["code"] == "timeout" and out["error"]["details"]["delivered"] is True

    def test_dry_run_is_unchanged(self, fake_env):
        code, out = run_json("--dry-run", "chat", "send", "-s", S1, "hello")
        assert code == 0 and out["data"]["executed"] is False


class TestApprovalsScope:
    def test_archived_session_call_is_unresolved_not_pending(self, fake_env):
        _append(S3, _user("do it", "u3"), {
            "type": "assistant", "uuid": "a3", "timestamp": "2026-01-01T00:00:00Z",
            "message": {"id": "m3", "role": "assistant",
                        "content": [{"type": "tool_use", "id": "t-old", "name": "Bash", "input": {"command": "make"}}]}})
        code, out = run_json("approvals", "list", "-s", S3, "--min-wait", "0")
        assert code == 0 and out["data"]["count"] == 0 and out["data"]["pending"] == []
        assert [u["state"] for u in out["data"]["unresolved"]] == ["unresolved_session_not_live"]
        assert run_json("approvals", "list", "--min-wait", "0")[1]["data"]["unresolved"] == []

    def test_live_session_call_has_a_state(self, fake_env):
        code, out = run_json("approvals", "list", "-s", S2)
        assert out["data"]["count"] == 1 and out["data"]["pending"][0]["state"] == "awaiting_approval"


class TestEnvelope:
    def test_unexpected_exception_keeps_json_envelope(self, fake_env, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("kaboom")
        monkeypatch.setattr(store, "list_sessions", boom)
        code, out = run_json("sessions", "list")
        assert code == 1 and out["ok"] is False and out["error"]["code"] == "unexpected_error"
        assert "kaboom" in out["error"]["message"]

    def test_doctor_reports_permission_separately(self, fake_env):
        checks = {c["check"]: c for c in run_json("app", "doctor")[1]["data"]["checks"]}
        assert {"ui_library", "ui_permission", "ui_automation"} <= set(checks)
        assert "granted" in checks["ui_permission"]

    def test_doctor_not_ready_without_permission(self, fake_env, monkeypatch):
        b = get_backend()
        monkeypatch.setattr(type(b), "ui_permission_status", lambda self: {"granted": False, "detail": "no"})
        checks = {c["check"]: c for c in run_json("app", "doctor")[1]["data"]["checks"]}
        assert checks["ui_permission"]["ok"] is False and checks["ui_automation"]["ok"] is False


# ------------------------------------------------- fixes from the v1.1.0 review
class TestReview110:
    def test_bad_flag_combination_is_rejected_before_sending(self, fake_env, monkeypatch):
        sent = []
        monkeypatch.setattr(cli_mod, "_ui", lambda *a, **k: sent.append(a) or {"executed": True})
        code, out = run_json("chat", "send", "-s", S1, "hello", "--wait", "10", "--no-verify")
        assert code == 2 and out["error"]["code"] == "usage_error" and sent == []
        code, out = run_json("--dry-run", "chat", "send", "-s", S1, "hello", "--wait", "10", "--no-verify")
        assert code == 2 and out["error"]["code"] == "usage_error"

    def test_send_focuses_the_message_box_before_pasting(self, fake_env):
        steps = run_json("--dry-run", "chat", "send", "-s", S1, "hello")[1]["data"]["steps"]
        kinds = [(s["do"], s.get("combo") or s.get("text")) for s in steps if s["do"] in ("keys", "paste")]
        assert kinds == [("keys", get_backend().translate_combo("cmd+shift+h")), ("paste", "hello"), ("keys", "enter")]

    def test_side_chat_ask_does_not_move_focus_to_the_main_box(self, fake_env):
        steps = run_json("--dry-run", "side-chat", "ask", "-s", S1, "why?")[1]["data"]["steps"]
        assert get_backend().translate_combo("cmd+shift+h") not in [s.get("combo") for s in steps]

    def _sent(self, monkeypatch, *records):
        def fake_ui(action, steps, session_id="__current__"):
            _append(S1, *records)
            return {"action": action, "executed": True, "dry_run": False, "steps": [], "verified": None}
        monkeypatch.setattr(cli_mod, "_ui", fake_ui)

    def test_reply_belongs_to_the_prompts_own_turn(self, fake_env, monkeypatch):
        """Two complete turns were recorded; the first prompt must get the first reply."""
        self._sent(monkeypatch, _user("first question", "u-a"), _assistant("first answer", "a-a"),
                   _user("second question", "u-b"), _assistant("second answer", "a-b"))
        code, out = run_json("chat", "send", "-s", S1, "first question", "--wait", "1")
        assert code == 0 and out["data"]["reply"]["text"] == "first answer"

    def test_old_queue_entry_does_not_count_as_delivery(self, fake_env, monkeypatch):
        _append(S1, {"type": "queue-operation", "operation": "enqueue", "content": "please go now",
                     "timestamp": "2026-01-02T09:00:00Z"})
        self._sent(monkeypatch)
        code, out = run_json("chat", "send", "-s", S1, "go", "--verify-timeout", "0")
        assert code == 1 and out["error"]["code"] == "prompt_not_delivered"

    def test_new_exact_queue_entry_counts_as_queued(self, fake_env, monkeypatch):
        self._sent(monkeypatch, {"type": "queue-operation", "operation": "enqueue", "content": "go",
                                 "timestamp": "2026-01-02T09:00:00Z"})
        code, out = run_json("chat", "send", "-s", S1, "go", "--verify-timeout", "0")
        assert code == 0 and out["data"]["delivered"] == "queued" and out["data"]["verified"] is True

    def test_stale_call_on_idle_process_is_unresolved(self, fake_env):
        proc_file = next((fake_env["home"] / "sessions").glob("*.json"))
        data = json.loads(proc_file.read_text(encoding="utf-8"))
        data["status"] = "idle"
        proc_file.write_text(json.dumps(data), encoding="utf-8")
        code, out = run_json("approvals", "list", "-s", S2, "--min-wait", "0")
        assert out["data"]["count"] == 0
        assert [u["state"] for u in out["data"]["unresolved"]] == ["unresolved_session_idle"]
        assert run_json("approvals", "list", "--min-wait", "0")[1]["data"]["count"] == 0

    def test_negative_index_without_separator(self, fake_env):
        assert run_json("terminal", "output", "-s", S1, "-1")[0] == 0
        assert run_json("chat", "show", "-1", "-s", S1)[1]["data"]["index"] == 9
        assert run_json("chat", "tool", "-1", "-s", S1)[0] == 0
        assert run_cli("chat", "copy-code", "nope", "-s", S1).exit_code == 2  # bad values are still refused


# ------------------------------------------------- fixes from the v1.2.0 review
class TestReview120:
    def _sent(self, monkeypatch, *records):
        seen = {}
        def fake_ui(action, steps, session_id="__current__"):
            seen["steps"] = steps
            _append(S1, *records)
            return {"action": action, "executed": True, "dry_run": False, "steps": [], "verified": None}
        monkeypatch.setattr(cli_mod, "_ui", fake_ui)
        monkeypatch.setattr(store.time, "sleep", lambda s: None)
        return seen

    def test_page_focus_stops_before_paste(self, fake_env, monkeypatch):
        """The review's live failure: a page in the Browser pane kept focus through the focus shortcut."""
        fb = _fake_backend(monkeypatch, role="AXWebArea")
        with pytest.raises(CliError) as err:
            ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert err.value.code == "composer_not_focused"
        assert not [c for c in fb.calls if c[0] == "paste"]
        assert [c for c in fb.calls if c[0] == "keys"] == [("keys", "cmd+shift+h")]  # no Enter either

    @pytest.mark.parametrize("role", ["AXTextArea", None])
    def test_text_or_unknown_focus_goes_ahead(self, fake_env, monkeypatch, role):
        fb = _fake_backend(monkeypatch, role=role)
        out = ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert ("paste", "hi") in fb.calls and out["checks"]["focused_role_before_paste"] == role

    def test_focus_check_can_be_switched_off(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch, role="AXWebArea")
        monkeypatch.setenv("CLI_ANYTHING_CLAUDE_DESKTOP_SKIP_FOCUS_CHECK", "1")
        ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert ("paste", "hi") in fb.calls

    def test_other_platforms_cannot_tell_focus(self):
        assert make_backend("linux").focused_role() is None and make_backend("windows").focused_role() is None

    def test_slash_presses_enter_twice_and_finds_the_command_record(self, fake_env, monkeypatch):
        seen = self._sent(monkeypatch, _user("<command-name>/context</command-name>", "u-slash"))
        code, out = run_json("chat", "slash", "context", "-s", S1)
        assert code == 0 and out["data"]["verified"] is True and out["data"]["command_recorded"] is True
        assert [s for s in seen["steps"] if s[0] == "keys"].count(("keys", "enter")) == 2

    def test_slash_left_in_the_box_is_not_reported_as_done(self, fake_env, monkeypatch):
        self._sent(monkeypatch)
        monkeypatch.setattr(store, "wait_for", lambda pred, timeout, interval=1.0: pred())
        code, out = run_json("chat", "compact", "-s", S1)
        assert out["data"]["verified"] is False and out["data"]["transcript_activity"] is False

    def test_queue_add_uses_the_queue_key_and_confirms(self, fake_env, monkeypatch):
        seen = self._sent(monkeypatch, {"type": "queue-operation", "operation": "enqueue", "content": "later please",
                                        "timestamp": "2026-01-02T09:00:00Z"})
        code, out = run_json("chat", "queue-add", "-s", S1, "later please", "--verify-timeout", "0")
        assert code == 0 and out["data"]["delivered"] == "queued" and out["data"]["verified"] is True
        assert seen["steps"][-1] == ("keys", "cmd+enter")

    def test_wait_on_a_turn_without_reply_is_not_success(self, fake_env, monkeypatch):
        self._sent(monkeypatch, _user("first question", "u-a"), _user("second question", "u-b"))
        code, out = run_json("chat", "send", "-s", S1, "first question", "--wait", "1")
        assert code == 1 and out["ok"] is False and out["error"]["code"] == "no_reply"
        assert out["error"]["details"]["delivered"] is True


# ------------------------------------------------- fixes from the v1.3.0 review
class TestReview130:
    _sent = TestReview120._sent

    def test_field_in_a_browser_page_stops_before_paste(self, fake_env, monkeypatch):
        """The review's live failure: an input on a page in the Browser pane received the prompt."""
        fb = _fake_backend(monkeypatch, role="AXTextField", page_url="http://127.0.0.1:8123/form.html")
        with pytest.raises(CliError) as err:
            ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert err.value.code == "composer_not_focused" and err.value.details["in_browser_page"] is True
        assert "browser pane" in err.value.hint and "browser toggle" not in err.value.hint
        assert not [c for c in fb.calls if c[0] == "paste"]

    def test_focus_is_checked_again_before_enter(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        real_paste = fb.paste_text
        def paste_then_lose_focus(text):
            real_paste(text)
            fb.page_url = "https://example.com/"
        fb.paste_text = paste_then_lose_focus
        with pytest.raises(CliError) as err:
            ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert err.value.code == "composer_not_focused"
        assert ("keys", "enter") not in fb.calls

    @pytest.mark.parametrize("url", ["https://claude.ai/epitaxy/x", "https://app.claude.ai/", None])
    def test_claude_own_page_or_unknown_goes_ahead(self, fake_env, monkeypatch, url):
        fb = _fake_backend(monkeypatch, page_url=url)
        ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert ("paste", "hi") in fb.calls and ("keys", "enter") in fb.calls

    def test_hint_commands_exist(self, fake_env):
        assert run_json("--dry-run", "browser", "pane", "-s", S1)[0] == 0

    def test_unrelated_transcript_growth_is_not_verification(self, fake_env, monkeypatch):
        self._sent(monkeypatch, _assistant("something else entirely", "a-other"))
        monkeypatch.setattr(store, "wait_for", lambda pred, timeout, interval=1.0: pred())
        code, out = run_json("chat", "slash", "context", "-s", S1)
        d = out["data"]
        assert d["verified"] is None and d["transcript_activity"] is True and d["command_recorded"] is False

    def test_queue_add_not_seen_in_files_is_unknown_not_an_error(self, fake_env, monkeypatch):
        self._sent(monkeypatch)
        code, out = run_json("chat", "queue-add", "-s", S1, "later please", "--verify-timeout", "0")
        assert code == 0 and out["data"]["verified"] is None and out["data"]["delivered"] == "unknown"
        assert "NOT send it" in out["data"]["note"]


# ------------------------------------------------- fixes from the v1.4.0 review
class TestReview140:
    _sent = TestReview120._sent

    @pytest.mark.parametrize("urls", [
        ["about:srcdoc", "http://127.0.0.1:8123/outer.html"],   # the review's live failure: a nested frame
        ["about:srcdoc"], [None], ["file:///x.html"],           # address unknown or not Claude's
        ["about:blank", "https://claude.ai/epitaxy"],           # a frame inside Claude's page is not the message box
    ])
    def test_nested_or_unknown_page_stops_before_paste(self, fake_env, monkeypatch, urls):
        fb = _fake_backend(monkeypatch, role="AXTextField", page_urls=urls)
        with pytest.raises(CliError) as err:
            ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert err.value.code == "composer_not_focused"
        assert not [c for c in fb.calls if c[0] == "paste"]

    def test_no_page_reported_is_unknown_and_goes_ahead(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch, role=None, page_urls=[])
        ui.perform("chat send", ui.open_session_steps(S1) + cli_mod._send_steps("hi"))
        assert ("paste", "hi") in fb.calls

    def test_every_enter_of_a_slash_command_is_guarded(self):
        steps = cli_mod._send_steps("/compact", repeat_send=True)
        enters = [i for i, s in enumerate(steps) if s == ("keys", "enter")]
        assert len(enters) == 2 and all(steps[i - 1] == ("text_focus",) for i in enters)

    def test_quoted_marker_in_an_assistant_record_is_not_the_command(self, fake_env, monkeypatch):
        self._sent(monkeypatch, _assistant("You ran <command-name>/context</command-name> earlier.", "a-quote"),
                   _user("I typed <command-name>/context</command-name> in a sentence", "u-quote"))
        monkeypatch.setattr(store, "wait_for", lambda pred, timeout, interval=1.0: pred())
        d = run_json("chat", "slash", "context", "-s", S1)[1]["data"]
        assert d["command_recorded"] is False and d["verified"] is None

    def test_command_record_with_text_blocks_counts(self):
        rec = {"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": "<command-name>/compact</command-name>\n<command-message>compact</command-message>"}]}}
        assert cli_mod._command_recorded(json.dumps(rec) + "\n", "compact") is True
        assert cli_mod._command_recorded(json.dumps(rec)[:-20], "compact") is False  # cut line


# ------------------------------------------------- fixes from the v1.5.0 review
class TestReview150:
    def test_reported_pre_paste_role_is_the_first_sample(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        # samples 2 and 3 are the empty-box and paste checks, which do not report a role
        roles = iter(["AXTextArea", "-", "-", "AXTextField", "AXComboBox"])
        fb.focused_context = lambda: {"role": next(roles), "page_url": None, "page_urls": []}
        out = ui.perform("chat slash", ui.open_session_steps(S1) + cli_mod._send_steps("/context", repeat_send=True))
        assert out["checks"]["focused_role_before_paste"] == "AXTextArea"
        assert out["checks"]["focused_roles"] == ["AXTextArea", "AXTextField", "AXComboBox"]


# ------------------------------------------- fixes from the field report on v1.5.1
def _tree(*rows):
    """Flat accessibility nodes from (depth, role, subrole, label[, value]) rows, in screen order."""
    nodes, last = [], {}
    for i, row in enumerate(rows):
        depth, role, subrole, label = row[:4]
        value = row[4] if len(row) > 4 else None
        nodes.append({"i": i, "parent": last.get(depth - 1, -1), "depth": depth, "role": role, "subrole": subrole,
                      "title": label if role != "AXStaticText" else "", "description": "",
                      "value": label if role == "AXStaticText" else value})
        last[depth] = i
    return nodes


class TestReport151:
    # 1 + "choose an existing workspace / project / environment"
    def test_new_session_in_a_folder_uses_the_apps_link(self, fake_env):
        code, out = run_json("--dry-run", "sessions", "new", "--folder", str(fake_env["proj_a"]))
        assert code == 0 and out["data"]["route"] == "link" and out["data"]["folders"] == [str(fake_env["proj_a"].resolve())]
        url = out["data"]["steps"][0]["url"]
        from urllib.parse import parse_qs, urlparse
        assert url.startswith("claude://code/new?folder=") and " " not in url and "/" not in url.split("?", 1)[1]
        assert parse_qs(urlparse(url).query)["folder"] == [str(fake_env["proj_a"].resolve())]
        assert all(s["do"] not in ("keys", "paste") for s in out["data"]["steps"])  # no key is needed to pick the folder

    def test_new_session_by_project_and_preset(self, fake_env):
        a = str(fake_env["proj_a"].resolve())
        assert run_json("--dry-run", "sessions", "new", "--project", "alpha")[1]["data"]["folders"] == [a]
        out = run_json("--dry-run", "sessions", "new", "--preset", "alpha")[1]["data"]
        assert out["folders"] == [a] and out["chosen_by"] == "preset" and out["preset"]["model"] == "claude-test-1"
        assert run_json("sessions", "new", "--project", "nope")[1]["error"]["code"] == "project_not_found"
        assert run_json("sessions", "new", "--preset", "nope")[1]["error"]["code"] == "preset_not_found"
        assert run_json("sessions", "new", "--folder", str(fake_env["proj_a"] / "missing"))[1]["error"]["code"] == "folder_missing"

    def test_new_session_prompt_file_and_prefill(self, fake_env):
        f = fake_env["proj_a"] / "a.py"
        out = run_json("--dry-run", "sessions", "new", "--folder", str(fake_env["proj_a"]), "--file", str(f), "--prompt", "hi there")[1]["data"]
        assert "file=" in out["steps"][0]["url"] and "q=" not in out["steps"][0]["url"]
        assert {"do": "paste", "text": "hi there"} in out["steps"] and out["steps"][-1] == {"do": "keys", "combo": "enter"}
        pre = run_json("--dry-run", "sessions", "new", "--prompt", "hi there", "--prefill")[1]["data"]
        assert pre["steps"][0]["url"] == "claude://code/new?q=hi%20there" and len(pre["steps"]) == 2
        assert run_json("sessions", "new", "--prefill")[0] == 2

    def test_new_session_reports_draft_trust_and_the_created_session(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        monkeypatch.setattr(cli_mod, "get_backend", lambda: fb, raising=False)
        (fake_env["home"] / ".claude.json").write_text(json.dumps({"primaryApiKey": "SECRET", "projects": {
            str(fake_env["proj_a"].resolve()): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")
        code, out = run_json("sessions", "new", "--folder", str(fake_env["proj_b"]))
        d = out["data"]
        assert code == 0 and d["draft"] is True and d["session_created"] is False
        assert d["workspace_trusted"] == {str(fake_env["proj_b"].resolve()): False} and "Trust this workspace" in d["note"]
        assert "SECRET" not in json.dumps(out)
        new_id = "local_99999999-0000-4000-8000-000000000009"
        orig = fb.send_keys
        def keys(combo):
            orig(combo)
            if combo == "enter":
                (fake_env["sdir"] / f"{new_id}.json").write_text(json.dumps(
                    {"sessionId": new_id, "cliSessionId": "c9", "cwd": str(fake_env["proj_a"].resolve()), "title": "new"}), encoding="utf-8")
        fb.send_keys = keys
        d = run_json("sessions", "new", "--folder", str(fake_env["proj_a"]), "--prompt", "go", "--wait-session", "3")[1]["data"]
        assert d["session_created"] is True and d["session_id"] == new_id and d["verified"] is True
        assert d["workspace_trusted"] == {str(fake_env["proj_a"].resolve()): True}

    def test_workspaces_lists_projects_presets_and_trusted_folders(self, fake_env):
        extra = fake_env["proj_a"].parent / "gamma"
        extra.mkdir()
        (fake_env["home"] / ".claude.json").write_text(json.dumps({"projects": {
            str(extra): {"hasTrustDialogAccepted": True}, str(fake_env["proj_b"]): {"hasTrustDialogAccepted": False}}}), encoding="utf-8")
        rows = {r["name"]: r for r in run_json("sessions", "workspaces")[1]["data"]["workspaces"]}
        assert rows["alpha"]["kinds"] == ["project", "preset"] and rows["alpha"]["preset"] == "alpha"
        assert rows["gamma"]["kinds"] == ["trusted"] and rows["gamma"]["trusted"] is True
        assert rows["beta"]["trusted"] is False and rows["beta"]["start_with"].startswith("sessions new --folder ")
        assert [r["name"] for r in run_json("sessions", "workspaces", "-q", "gam")[1]["data"]["workspaces"]] == ["gamma"]

    # 2, 3, 9
    def test_needs_input_gives_reasons_and_a_start_time(self, fake_env):
        d = run_json("sessions", "status", "-s", S2)[1]["data"]
        kinds = [r["reason"] for r in d["needs_input_reasons"]]
        assert d["status"] == "needs_input" and "tool_approval" in kinds and "reply_asks_something" in kinds
        assert d["needs_input_since"] and d["waiting_seconds"] >= 60
        assert run_json("sessions", "status", "-s", S1)[1]["data"]["needs_input_reasons"] == []

    def test_untrusted_folder_and_unknown_dialog_are_named(self, fake_env):
        rec = json.loads((fake_env["sdir"] / f"{S1}.json").read_text())
        rec["interruptedAwaitingPerson"] = False
        (fake_env["sdir"] / f"{S1}.json").write_text(json.dumps(rec), encoding="utf-8")
        (fake_env["home"] / "sessions" / "7.json").write_text(json.dumps(
            {"pid": 7, "sessionId": C1, "hostSessionId": S1, "status": "waiting", "statusUpdatedAt": 1767348000000}), encoding="utf-8")
        d = run_json("sessions", "status", "-s", S1)[1]["data"]
        assert d["status"] == "needs_input" and d["pending_tool_calls"] == []
        assert [r["reason"] for r in d["needs_input_reasons"]] == ["app_dialog_or_unknown"]  # trust file absent: unknown
        assert "window dialogs" in d["needs_input_reasons"][0]["detail"] and d["needs_input_since"].startswith("2026-01-02")
        (fake_env["home"] / ".claude.json").write_text(json.dumps({"projects": {}}), encoding="utf-8")
        d = run_json("sessions", "status", "-s", S1)[1]["data"]
        assert [r["reason"] for r in d["needs_input_reasons"]] == ["workspace_trust"]

    def test_dialogs_are_read_from_the_window_tree(self):
        nodes = _tree((0, "AXApplication", "", "Claude"), (1, "AXWindow", "AXStandardWindow", "Claude"),
                      (2, "AXGroup", "AXApplicationDialog", "Switch model"),
                      (3, "AXStaticText", "", "Opus 5.5's safeguards flagged this session"),
                      (3, "AXRadioButton", "", "Switch to Opus 4.8", 1), (3, "AXRadioButton", "", "Stay", 0),
                      (3, "AXButton", "", "Submit"),
                      (2, "AXGroup", "", ""), (3, "AXStaticText", "", "Trust this workspace?"),
                      (3, "AXStaticText", "", "Claude Code may read, write or execute files in this folder."),
                      (3, "AXButton", "", "Trust"), (3, "AXButton", "", "Cancel"),
                      (2, "AXTextArea", "", "message box"))
        found = dialogs.find_dialogs(nodes)
        assert [d["kind"] for d in found] == ["model_safeguard", "workspace_trust"]
        assert found[0]["buttons"] == ["Submit"] and found[0]["choices"][0] == {"label": "Switch to Opus 4.8", "selected": True, "type": "RadioButton"}
        assert found[1]["buttons"] == ["Trust", "Cancel"] and "a person" in found[1]["who_answers"].lower()
        assert dialogs.find_dialogs(_tree((0, "AXApplication", "", "Claude"), (1, "AXButton", "", "Send"))) == []
        assert dialogs.find_text(nodes, "trust")[0]["text"] == "Trust this workspace?"

    def test_window_dialogs_command(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        monkeypatch.setattr(cli_mod, "get_backend", lambda: fb)
        fb.window_nodes = lambda: None
        d = run_json("window", "dialogs")[1]["data"]
        assert d["readable"] is False and d["count"] is None and "screenshot" in d["hint"]
        fb.window_nodes = lambda: _tree((0, "AXApplication", "", "Claude"), (1, "AXSheet", "", "Open"), (2, "AXButton", "", "Cancel"))
        d = run_json("window", "dialogs")[1]["data"]
        assert d["readable"] is True and d["count"] == 1 and d["dialogs"][0]["buttons"] == ["Cancel"]
        assert run_json("sessions", "status", "-s", S1, "--dialogs")[1]["data"]["app_dialogs"]["count"] == 1
        assert run_json("window", "find", "cancel")[1]["data"]["count"] == 1

    # 4
    def test_fork_prefix_does_not_hide_a_delivered_prompt(self, fake_env):
        rec = store.find_record(S1)
        path = store.session_transcripts(rec)[-1]
        before = len(cli_mod._conv(rec).messages)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n" + json.dumps({"type": "user", "uuid": "fork1", "timestamp": "2026-01-02T00:00:00Z", "message": {
                "role": "user", "content": "<system-reminder>\n## The user forked this session\nabc\n</system-reminder>\n\nThis is a test."}}) + "\n")
        assert cli_mod._find_prompt(rec, "This is a test.", before) is not None
        assert cli_mod._find_prompt(rec, "is a test.", before) is None  # still exact, not a substring

    # 5, 6, 14
    def test_failsafe_is_checked_before_anything_is_typed(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        fb.failsafe_tripped = lambda: True
        with pytest.raises(CliError) as e:
            ui.perform("chat send", cli_mod._send_steps("hello"))
        assert e.value.code == "ui_failsafe" and e.value.details["typed"] is False and not [c for c in fb.calls if c[0] in ("keys", "paste")]

    def test_abort_after_paste_says_the_text_is_still_there(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        def keys(combo):
            if combo == "enter":
                raise CliError("ui_failsafe", "aborted. Nothing more was sent.")
            fb.calls.append(("keys", combo))
        fb.send_keys = keys
        with pytest.raises(CliError) as e:
            ui.perform("chat send", cli_mod._send_steps("hello"))
        assert e.value.details["typed"] is True and e.value.details["sent"] is False
        assert "still there" in e.value.message and "clear-composer" in e.value.hint

    def test_send_stops_on_a_filled_message_box_and_on_a_lost_paste(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        fb.focused_context = lambda: {"role": "AXTextArea", "page_urls": [], "value": "left over"}
        with pytest.raises(CliError) as e:
            ui.perform("chat send", cli_mod._send_steps("hello"))
        assert e.value.code == "composer_not_empty" and e.value.details["composer"] == "left over" and ("paste", "hello") not in fb.calls
        box = {"v": "left over"}
        fb.focused_context = lambda: {"role": "AXTextArea", "page_urls": [], "value": box["v"]}
        fb.paste_text = lambda text: box.update(v=box["v"] + text)
        ui.perform("chat send", cli_mod._send_steps("hello", append=True))  # asked for on purpose
        box = {"v": ""}
        fb.calls.clear()
        fb.focused_context = lambda: {"role": "AXTextArea", "page_urls": [], "value": box["v"]}
        fb.paste_text = lambda text: (fb.calls.append(("paste", text)), box.update(v="v"))  # cmd+v arrived as "v"
        monkeypatch.setattr(ui.time, "sleep", lambda s: None)
        with pytest.raises(CliError) as e:
            ui.perform("chat send", cli_mod._send_steps("hello world"))
        assert e.value.code == "paste_not_applied" and e.value.details["composer"] == "v" and ("keys", "enter") not in fb.calls
        fb.paste_text = lambda text: box.update(v="hello\nworld ")
        box["v"] = ""
        out = ui.perform("chat send", cli_mod._send_steps("hello world"))
        assert out["checks"]["paste_seen_in_field"] is True

    def test_composer_read_and_clear(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        monkeypatch.setattr(cli_mod, "get_backend", lambda: fb)
        box = {"v": "vaR"}
        fb.focused_context = lambda: {"role": "AXTextArea", "page_urls": ["https://claude.ai/x"], "value": box["v"]}
        d = run_json("chat", "composer", "-s", S1)[1]["data"]
        assert d["text"] == "vaR" and d["empty"] is False and d["readable"] is True
        fb.calls.clear()
        fb.window_nodes = lambda: None
        d = run_json("chat", "composer", "--no-focus", "-s", S1)[1]["data"]
        assert d["text"] == "vaR" and d["read_from"] == "focused_field" and fb.calls == []  # nothing pressed, nothing opened
        fb.window_nodes = lambda: [{"i": 0, "parent": -1, "depth": 0, "role": "AXTextArea", "subrole": "", "title": "Prompt",
                                    "description": "Prompt", "value": "\n"}]
        d = run_json("chat", "composer", "--no-focus", "-s", S1)[1]["data"]
        assert d["read_from"] == "window" and d["empty"] is True and d["text"] == "\n" and fb.calls == []
        orig = fb.send_keys
        fb.send_keys = lambda combo: (orig(combo), box.update(v="") if combo == "backspace" else None)
        d = run_json("chat", "clear-composer", "-s", S1)[1]["data"]
        assert d["cleared"] is True and d["verified"] is True and ("keys", "cmd+a") in fb.calls
        dry = run_json("--dry-run", "chat", "clear-composer", "-s", S1)[1]["data"]
        assert [s.get("combo") for s in dry["steps"] if s["do"] == "keys"] == ["cmd+shift+h", "cmd+a", "backspace"]

    # 7
    def test_window_screenshot(self, fake_env, monkeypatch, tmp_path):
        fb = _fake_backend(monkeypatch)
        monkeypatch.setattr(cli_mod, "get_backend", lambda: fb)
        def shot(path):
            path.write_bytes(b"\x89PNG....")
            return {"scope": "window", "window_id": 5, "window_title": "Claude", "bounds": {"x": 0, "y": 0, "width": 10, "height": 10},
                    "tool": "fake", "screen_recording_granted": True}
        fb.screenshot_window = shot
        target = tmp_path / "w.png"
        d = run_json("window", "screenshot", "-o", str(target))[1]["data"]
        assert d["captured"] is True and d["path"] == str(target.resolve()) and d["size"] == 8 and d["scope"] == "window"
        assert run_json("window", "screenshot", "-o", str(target))[1]["error"]["code"] == "file_exists"
        assert run_json("window", "screenshot", "-o", str(tmp_path / "w.jpg"))[0] == 2
        assert run_json("--dry-run", "window", "screenshot")[1]["data"]["captured"] is False

    # 8
    def test_changes_find_the_repository_inside_the_session_folder(self, fake_env):
        import subprocess
        repo = fake_env["proj_a"] / "inner"
        repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True, capture_output=True)
        git("init", "-q", "-b", "main"); (repo / "f.txt").write_text("one\n"); git("add", "."); git("commit", "-qm", "one")
        (repo / "f.txt").write_text("one\ntwo\n")
        code, out = run_json("changes", "files", "-s", S1, "--scope", "uncommitted")
        assert code == 0 and out["data"]["repository"] == str(repo.resolve()) and out["data"]["files"][0]["path"] == "f.txt"
        assert run_json("git", "status", "-s", S1)[1]["data"]["branch"] == "main"
        other = fake_env["proj_a"] / "second"
        other.mkdir(); subprocess.run(["git", "init", "-q"], cwd=other, check=True)
        err = run_json("changes", "files", "-s", S1)[1]["error"]
        assert err["code"] == "multiple_repos" and "inner" in err["hint"] and "second" in err["hint"]
        assert run_json("changes", "files", "-s", S1, "--dir", "inner", "--scope", "uncommitted")[0] == 0
        assert run_json("changes", "files", "-s", S2)[1]["error"]["code"] == "not_a_git_repo"

    # 10
    def test_missing_usage_is_unknown_not_zero(self, fake_env):
        rows = [r for r in transcript.read_records(store.session_transcripts(store.find_record(S1))) if r.get("type") != "cost-state"]
        rows.append({"type": "assistant", "uuid": "u9", "message": {"id": "m9", "role": "assistant", "content": [{"type": "text", "text": "x"}],
                                                                     "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}}})
        u = transcript.Conversation(rows).usage()
        assert u["cost_usd"] is None and u["cost_known"] is False and u["usage_source"] == "messages"
        assert u["tokens"]["output"] >= 5 and "unknown" in u["note"]
        empty = transcript.Conversation([]).usage()
        assert empty["cost_usd"] is None and empty["tokens"] is None and empty["usage_source"] is None
        zero = transcript.Conversation([{"type": "cost-state", "totalCostUSD": 0, "modelUsage": {}}]).usage()
        assert zero["cost_usd"] is None and zero["cost_known"] is False

    def test_usage_total_over_sessions(self, fake_env):
        d = run_json("sessions", "usage", "--total", "--all")[1]["data"]
        assert d["sessions"] == 3 and len(d["by_session"]) == 3
        assert d["sessions_with_unknown_cost"] == sum(1 for r in d["by_session"] if not r["cost_known"])
        assert d["cost_is_complete"] is (d["sessions_with_unknown_cost"] == 0)
        assert run_json("sessions", "usage", "--total", "--project", "beta")[1]["data"]["sessions"] == 1

    # 13
    def test_doctor_names_who_needs_the_grant(self, fake_env, monkeypatch):
        d = run_json("app", "doctor")[1]["data"]
        assert "permission_holder" in d and "python" in d["permission_holder"]
        assert any(c["check"] == "screenshot_permission" for c in d["checks"])
        d = run_json("--dry-run", "app", "doctor", "--request-permission", "--open-settings", "accessibility")[1]["data"]
        assert d["permission_request"] == {"requested": False, "dry_run": True} and d["settings_opened"] is None

    def test_macos_permission_holder_and_settings_pane(self, force_os, monkeypatch):
        b = force_os("macos")
        opened = []
        monkeypatch.setattr(b, "open_url", lambda url: opened.append(url))
        assert b.open_permission_settings("screen-recording").endswith("Privacy_ScreenCapture") and len(opened) == 1
        from cli_anything.claude_desktop.plat import macos
        monkeypatch.setattr(macos, "run", lambda cmd, **kw: type("P", (), {"returncode": 0, "stdout": "1 /Applications/X.app/Contents/MacOS/helper\n", "stderr": ""})())
        holder = b.permission_holder()
        assert holder["likely_holder"].endswith("helper") and holder["process_chain"][0]["program"].endswith("helper")


# --------------------------------------------------------- compatibility check
def _no_machine_checks(monkeypatch):
    """Leave out the checks that look at this machine's real app (not installed on a CI runner)."""
    from cli_anything.claude_desktop.core import compat
    for name in ("check_version", "check_bundle", "check_window"):
        monkeypatch.setattr(compat, name, lambda *a, **k: [])


class TestCompat:
    def _run(self, *args):
        return run_json("app", "compat", *args)

    def test_healthy_data_has_no_failures(self, fake_env, monkeypatch):
        _no_machine_checks(monkeypatch)
        code, out = self._run()
        d = out["data"]
        by = {c["check"]: c for c in d["checks"]}
        assert code == 0 and d["compatible"] is True and d["summary"]["fail"] == 0
        assert by["session_record_fields"]["status"] == "pass" and by["transcript_format"]["status"] == "pass"
        assert by["saved_environments"]["status"] == "pass" and by["live_process_records"]["status"] == "pass"
        assert "shortcuts" in d["not_checked"].lower()

    def test_changed_record_format_fails_and_names_the_commands(self, fake_env):
        for f in fake_env["sdir"].glob("local_*.json"):
            rec = json.loads(f.read_text())
            rec["cliSession"] = rec.pop("cliSessionId")  # the app renamed a field
            f.write_text(json.dumps(rec), encoding="utf-8")
        d = self._run()[1]["data"]
        bad = {c["check"]: c for c in d["checks"] if c["status"] == "fail"}
        assert d["result"] == "fail" and d["compatible"] is False
        assert "cliSessionId" in bad["session_record_fields"]["detail"] and "transcript" in bad["session_record_fields"]["affects"]
        code, out = self._run("--strict")
        assert code == 1 and out["error"]["code"] == "incompatible_app" and out["error"]["details"]["result"] == "fail"

    def test_unknown_process_state_and_unreadable_transcript(self, fake_env):
        (fake_env["home"] / "sessions" / "4242.json").write_text(json.dumps(
            {"pid": 4242, "sessionId": "c", "hostSessionId": S2, "status": "hibernating"}), encoding="utf-8")
        path = store.session_transcripts(store.find_record(S2))[-1]
        path.write_text("\n".join(json.dumps({"kind": "msg", "body": "x"}) for _ in range(3)), encoding="utf-8")
        by = {c["check"]: c for c in self._run()[1]["data"]["checks"]}
        assert by["live_process_records"]["status"] == "warn" and "hibernating" in by["live_process_records"]["detail"]
        assert by["transcript_format"]["status"] == "fail"

    def test_bundle_markers(self, fake_env, monkeypatch, tmp_path):
        from cli_anything.claude_desktop.core import compat
        asar = tmp_path / "app.asar"
        asar.write_bytes(b" ".join(m.encode() for m, _ in compat.BUNDLE_MARKERS if m != "code/new"))
        monkeypatch.setattr(compat, "bundle_file", lambda: asar)
        by = {c["check"]: c for c in compat.check_bundle()}
        assert by["bundle:code/new"]["status"] == "fail" and "sessions new" in by["bundle:code/new"]["affects"]
        assert by["bundle:/epitaxy"]["status"] == "pass"
        monkeypatch.setattr(compat, "bundle_file", lambda: None)
        assert compat.check_bundle()[0]["status"] == "unknown"

    def test_baseline_notices_an_update(self, fake_env, monkeypatch):
        from cli_anything.claude_desktop.core import compat
        b = get_backend()
        monkeypatch.setattr(type(b), "is_app_installed", lambda self: True)
        monkeypatch.setattr(type(b), "app_version", lambda self: compat.VERIFIED_APP_VERSION)
        monkeypatch.setattr(compat, "check_bundle", lambda: [])
        d = self._run("--save-baseline")[1]["data"]
        assert d["baseline_saved"] is True and compat.load_baseline()["app_version"] == compat.VERIFIED_APP_VERSION
        by = {c["check"]: c for c in self._run()[1]["data"]["checks"]}
        assert by["app_version"]["status"] == "pass" and by["app_updated_since_baseline"]["status"] == "pass"
        monkeypatch.setattr(type(b), "app_version", lambda self: "19.0.0")
        d = self._run()[1]["data"]
        by = {c["check"]: c for c in d["checks"]}
        assert by["app_version"]["status"] == "warn" and by["app_updated_since_baseline"]["status"] == "warn"
        assert d["result"] == "warn" and d["compatible"] is True
        assert all(c["status"] != "pass" for c in self._run("--problems")[1]["data"]["checks"])

    def test_baseline_is_not_saved_when_a_check_fails(self, fake_env):
        from cli_anything.claude_desktop.core import compat
        for f in fake_env["sdir"].glob("local_*.json"):
            rec = json.loads(f.read_text()); rec.pop("cwd"); f.write_text(json.dumps(rec), encoding="utf-8")
        d = self._run("--save-baseline")[1]["data"]
        assert d["baseline_saved"] is False and compat.load_baseline() == {}

    def test_message_box_check(self, fake_env, monkeypatch):
        from cli_anything.claude_desktop.core import compat
        b = make_backend("macos")
        monkeypatch.setattr(compat, "get_backend", lambda: b)
        box = {"i": 0, "parent": -1, "depth": 0, "role": "AXTextArea", "subrole": "", "title": "Prompt", "description": "", "value": ""}
        monkeypatch.setattr(type(b), "window_nodes", lambda self, *a, **k: [box])
        assert [c["status"] for c in compat.check_window()] == ["pass", "pass"]
        monkeypatch.setattr(type(b), "window_nodes", lambda self, *a, **k: [dict(box, title="Message")])
        assert compat.check_window()[1]["status"] == "warn"
        monkeypatch.setattr(type(b), "window_nodes", lambda self, *a, **k: None)
        assert compat.check_window()[0]["status"] == "unknown"


class TestCompatFix:
    def _rename(self, fake_env, old, new):
        for f in fake_env["sdir"].glob("local_*.json"):
            rec = json.loads(f.read_text())
            rec[new] = rec.pop(old)
            f.write_text(json.dumps(rec), encoding="utf-8")

    def test_fix_maps_a_renamed_transcript_id_back(self, fake_env, monkeypatch):
        _no_machine_checks(monkeypatch)
        self._rename(fake_env, "cliSessionId", "agentSessionId")
        assert run_json("chat", "read", "-s", S1)[1]["data"]["total"] == 0  # broken: no transcript found
        code, out = run_json("app", "compat", "--fix")
        fix = out["data"]["fix"]
        assert code == 0 and fix["applied"][0]["field"] == "cliSessionId" and fix["applied"][0]["now_read_from"] == "agentSessionId"
        assert fix["summary_before"]["fail"] >= 1 and fix["summary_after"]["fail"] == 0
        assert out["data"]["result"] == "warn" and any(c["check"] == "overrides_in_use" for c in out["data"]["checks"])
        assert run_json("chat", "read", "-s", S1)[1]["data"]["total"] == 9  # works again, no code change
        before = {f: f.read_text() for f in fake_env["sdir"].glob("local_*.json")}
        run_json("app", "compat", "--fix")
        assert before == {f: f.read_text() for f in fake_env["sdir"].glob("local_*.json")}  # the app's data is never written
        assert run_json("app", "compat", "--reset-fixes")[1]["data"]["result"] == "fail"

    def test_fix_maps_a_renamed_folder_and_never_guesses(self, fake_env):
        self._rename(fake_env, "cwd", "workspaceDir")
        fix = run_json("app", "compat", "--fix")[1]["data"]["fix"]
        assert fix["applied"][0]["now_read_from"] == "workspaceDir"
        assert run_json("files", "tree", "-s", S1)[0] == 0
        run_json("app", "compat", "--reset-fixes")
        for f in fake_env["sdir"].glob("local_*.json"):
            rec = json.loads(f.read_text())
            rec["otherPlace"] = rec["workspaceDir"]  # two fields fit equally well
            rec["thirdPlace"] = rec.pop("workspaceDir")
            f.write_text(json.dumps(rec), encoding="utf-8")
        fix = run_json("app", "compat", "--fix")[1]["data"]["fix"]
        assert fix["applied"] == [] and any("no single field" in m["problem"] for m in fix["needs_a_person"])

    def test_session_id_falls_back_to_the_file_name(self, fake_env):
        self._rename(fake_env, "sessionId", "id")
        assert run_json("sessions", "list")[1]["data"]["count"] == 2

    def test_fix_learns_a_renamed_message_box(self, fake_env, monkeypatch):
        from cli_anything.claude_desktop.core import compat
        b = make_backend("macos")
        monkeypatch.setattr(compat, "get_backend", lambda: b)
        node = lambda title: {"i": 0, "parent": -1, "depth": 0, "role": "AXTextArea", "subrole": "", "title": title, "description": "", "value": "hi"}
        nodes = [node("Message Claude"), node("Find in page")]
        monkeypatch.setattr(type(b), "window_nodes", lambda self, *a, **k: nodes)
        assert dialogs.message_boxes(nodes) == []
        fix = compat.fix()
        assert fix["applied"][0] == {"fix": "message_box_name", "now_named": "Message Claude",
                                     "detail": "The message box is now found by the name 'Message Claude'."}
        assert dialogs.message_boxes(nodes) == ["hi"] and compat.check_window()[1]["status"] == "pass"

    def test_a_moved_shortcut_is_set_by_hand(self, fake_env):
        d = run_json("shortcuts", "set", "toggle-diff", "Cmd+Shift+G")[1]["data"]
        assert d["combo"] == "cmd+shift+g" and d["default"] == "cmd+shift+d"
        steps = run_json("--dry-run", "changes", "pane", "-s", S1)[1]["data"]["steps"]
        assert steps[-1]["combo"].endswith("shift+g")
        row = next(r for r in run_json("shortcuts", "list")[1]["data"]["shortcuts"] if r["name"] == "toggle-diff")
        assert row["overridden"] is True and row["default"] == "cmd+shift+d"
        assert run_json("shortcuts", "set", "nope", "cmd+g")[1]["error"]["code"] == "unknown_shortcut"
        assert run_json("shortcuts", "reset", "toggle-diff")[1]["data"]["reset"] == ["toggle-diff"]
        assert run_json("--dry-run", "changes", "pane", "-s", S1)[1]["data"]["steps"][-1]["combo"].endswith("shift+d")
        assert any("shortcuts set" in m["do"] for m in run_json("app", "compat", "--fix")[1]["data"]["fix"]["needs_a_person"])


# ------------------------------------------------ fixes from the v1.6.0 review
class TestReview160:
    def test_readable_mismatch_never_reaches_enter(self, fake_env, monkeypatch):  # finding 1
        fb = _fake_backend(monkeypatch)
        box = {"v": ""}
        fb.focused_context = lambda: {"role": "AXTextArea", "page_urls": [], "value": box["v"]}
        fb.paste_text = lambda text: box.update(v="wrong text")  # same size as the prompt, different words
        with pytest.raises(CliError) as e:
            ui.perform("chat send", cli_mod._send_steps("hello world"))
        assert e.value.code == "paste_not_applied" and ("keys", "enter") not in fb.calls

    def test_a_dialog_stops_the_send_before_anything_is_typed(self, fake_env, monkeypatch):  # finding 2
        fb = _fake_backend(monkeypatch)
        fb.window_nodes = lambda: _tree((0, "AXApplication", "", "Claude"), (1, "AXGroup", "AXApplicationDialog", "Trust"),
                                        (2, "AXStaticText", "", "Trust this workspace?"), (2, "AXButton", "", "Cancel"),
                                        (2, "AXButton", "", "Trust workspace"))
        monkeypatch.setattr(cli_mod, "get_backend", lambda: fb)
        (fake_env["home"] / ".claude.json").write_text(json.dumps({"projects": {
            str(fake_env["proj_a"].resolve()): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")
        code, out = run_json("sessions", "new", "--folder", str(fake_env["proj_a"]), "--prompt", "go")
        err = out["error"]
        assert code == 1 and err["code"] == "blocked_by_dialog" and err["details"]["typed"] is False
        assert err["details"]["dialogs"][0]["kind"] == "workspace_trust" and "person" in err["hint"]
        assert not [c for c in fb.calls if c[0] in ("keys", "paste")]  # the folder was trusted on record, the app still asked
        fb.window_nodes = lambda: None
        d = run_json("sessions", "new", "--folder", str(fake_env["proj_a"]))[1]["data"]
        assert d["workspace_trust_source"] == "claude_code_record" and "can still ask" in d["note"]

    def test_append_is_verified_against_the_combined_message(self, fake_env, monkeypatch):  # finding 3
        rec = store.find_record(S1)
        path = store.session_transcripts(rec)[-1]
        before = len(cli_mod._conv(rec).messages)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n" + json.dumps({"type": "user", "uuid": "ap1", "timestamp": "2026-01-02T00:00:00Z",
                                        "message": {"role": "user", "content": "draft words and more"}}) + "\n")
        assert cli_mod._find_prompt(rec, "and more", before) is None            # a normal send stays exact
        assert cli_mod._find_prompt(rec, "and more", before, appended=True)["text"] == "draft words and more"
        assert cli_mod._find_prompt(rec, "something else", before, appended=True) is None

    def test_dialog_scan_finds_the_permission_card_and_ignores_chat_text(self):  # finding 4
        card = _tree((0, "AXApplication", "", "Claude"), (1, "AXGroup", "", ""),
                     (2, "AXHeading", "", "Permission requested"), (2, "AXStaticText", "", "Bash: echo hi"),
                     (2, "AXButton", "", "Deny"), (2, "AXButton", "", "Allow once"))
        found = dialogs.find_dialogs(card)
        assert [d["kind"] for d in found] == ["permission_request"] and found[0]["buttons"] == ["Deny", "Allow once"]
        chat = _tree((0, "AXApplication", "", "Claude"), (1, "AXGroup", "", ""),
                     (2, "AXStaticText", "", "The app showed Trust this workspace? and I clicked cancel."),
                     (2, "AXButton", "", "Copy message"), (2, "AXButton", "", "Retry"))
        assert dialogs.find_dialogs(chat) == []
        big = [(0, "AXApplication", "", "Claude"), (1, "AXGroup", "", ""), (2, "AXStaticText", "", "Trust this workspace?")]
        big += [(2, "AXStaticText", "", f"line {i}") for i in range(80)] + [(2, "AXButton", "", "Trust workspace")]
        assert dialogs.find_dialogs(_tree(*big)) == []  # a whole page is not a card

    def test_window_dialogs_are_labelled_as_window_level(self, fake_env, monkeypatch):
        fb = _fake_backend(monkeypatch)
        monkeypatch.setattr(cli_mod, "get_backend", lambda: fb)
        fb.window_nodes = lambda: _tree((0, "AXApplication", "", "Claude"))
        d = run_json("sessions", "status", "-s", S1, "--dialogs")[1]["data"]["app_dialogs"]
        assert d["scope"] == "window" and "not tied to one session" in d["note"]

    def test_fix_does_not_take_any_existing_folder_for_the_session_folder(self, fake_env, tmp_path):  # finding 5
        cache = tmp_path / "cache"
        cache.mkdir()
        for f in fake_env["sdir"].glob("local_*.json"):
            rec = json.loads(f.read_text())
            rec.pop("cwd")
            rec["cacheDir"] = str(cache)
            f.write_text(json.dumps(rec), encoding="utf-8")
        fix = run_json("app", "compat", "--fix")[1]["data"]["fix"]
        assert fix["applied"] == [] and any("'cwd'" in m["problem"] for m in fix["needs_a_person"])

    def test_all_unknown_total_is_null(self, fake_env):  # finding 7
        d = run_json("sessions", "usage", "--total", "--project", "beta")[1]["data"]
        assert d["sessions"] == 1 and d["sessions_with_known_cost"] == 0
        assert d["cost_usd"] is None and d["cost_is_complete"] is False and "unknown" in d["note"]
        none = run_json("sessions", "usage", "--total", "--project", "no-such-folder")[1]["data"]
        assert none["sessions"] == 0 and none["cost_usd"] is None
