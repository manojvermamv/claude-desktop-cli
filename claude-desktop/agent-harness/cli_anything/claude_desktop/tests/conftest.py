"""Shared fixtures: a synthetic Claude Desktop data folder that mirrors the real layout."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

ACCOUNT, ORG = "acct-0000", "org-0000"
S1, S2, S3 = "local_11111111-aaaa-4aaa-8aaa-000000000001", "local_22222222-bbbb-4bbb-8bbb-000000000002", "local_33333333-cccc-4ccc-8ccc-000000000003"
C1, C2, C3 = "c1111111-0000-4000-8000-000000000001", "c2222222-0000-4000-8000-000000000002", "c3333333-0000-4000-8000-000000000003"
ENV_KEYS = ("CLAUDE_DESKTOP_DATA_DIR", "CLAUDE_DESKTOP_LOGS_DIR", "CLAUDE_CONFIG_DIR",
            "CLI_ANYTHING_CLAUDE_DESKTOP_STATE_DIR", "CLI_ANYTHING_CLAUDE_DESKTOP_PLATFORM",
            "CLI_ANYTHING_CLAUDE_DESKTOP_DRY_RUN")


def slug(path: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in path)


def _user(uuid, text, ts, **extra):
    return {"type": "user", "uuid": uuid, "timestamp": ts, "isSidechain": False,
            "origin": {"kind": "human"}, "permissionMode": "default",
            "message": {"role": "user", "content": text}, **extra}


def _asst(uuid, mid, blocks, ts, stop="end_turn", **extra):
    return {"type": "assistant", "uuid": uuid, "timestamp": ts, "isSidechain": False,
            "message": {"id": mid, "role": "assistant", "model": "claude-test-1", "content": blocks,
                        "stop_reason": stop, "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}},
            **extra}


def _result(uuid, tool_id, text, ts, decision=None, is_error=False):
    return {"type": "user", "uuid": uuid, "timestamp": ts, "isSidechain": False,
            "permissionDecision": decision or {"decision": "accept", "source": "config", "reasonType": "mode"},
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_id,
                                                     "content": [{"type": "text", "text": text}], "is_error": is_error}]}}


def transcript_one() -> list[dict]:
    """Three turns: text + code block, tool calls (bash, browser, todo), queue, plan."""
    t = "2026-01-01T10:00:%02dZ"
    return [
        {"type": "queue-operation", "operation": "enqueue", "content": "first prompt", "timestamp": t % 0},
        {"type": "queue-operation", "operation": "dequeue", "timestamp": t % 0},
        _user("u1", "Write a hello function in Python", t % 1),
        _asst("a1", "m1", [{"type": "thinking", "thinking": "Simple function."}], t % 2, stop=None),
        _asst("a1b", "m1", [{"type": "text", "text": "Here it is:\n\n```python\ndef hello():\n    return \"hello\"\n```\n\nDone."}], t % 3),
        {"type": "custom-title", "customTitle": "Hello function"},
        _user("u2", "Run the tests and open the docs page", t % 10),
        _asst("a2", "m2", [{"type": "tool_use", "id": "t1", "name": "mcp__ccd_turn__update_plan",
                             "input": {"intro": "Plan", "items": [{"content": "Run tests", "status": "in_progress"},
                                                                  {"content": "Open docs", "status": "pending"}]}}], t % 11, stop="tool_use"),
        _result("r1", "t1", "Plan shown", t % 12),
        _asst("a3", "m3", [{"type": "tool_use", "id": "t2", "name": "Bash",
                             "input": {"command": "pytest -q", "description": "Run the test suite"}},
                            {"type": "tool_use", "id": "t3", "name": "mcp__ccd_turn__update_plan", "input": {"advance": True}}], t % 13, stop="tool_use"),
        _result("r2", "t2", "3 passed in 0.01s", t % 14,
                decision={"decision": "accept", "source": "user_temporary", "grantScope": "once"}),
        _result("r3", "t3", "Plan updated", t % 14),
        _asst("a4", "m4", [{"type": "tool_use", "id": "t4", "name": "mcp__Claude_Browser__navigate",
                             "input": {"url": "https://example.com/docs"}}], t % 15, stop="tool_use"),
        _result("r4", "t4", "Navigated", t % 16),
        _asst("a5", "m5", [{"type": "text", "text": "Tests pass (3 passed) and the docs page is open.\n\n```bash\npytest -q\n```"}], t % 17),
        {"type": "queue-operation", "operation": "enqueue", "content": "queued while busy", "timestamp": t % 18},
        _user("u3", "Unicode check: café ✓ 日本語", t % 20),
        _asst("a6", "m6", [{"type": "text", "text": "Unicode is intact: café ✓ 日本語"}], t % 21),
        {"type": "assistant", "uuid": "side1", "isSidechain": True, "timestamp": t % 22,
         "message": {"id": "ms", "role": "assistant", "content": [{"type": "text", "text": "sidechain text"}]}},
        {"type": "cost-state", "totalCostUSD": 0.42, "totalLinesAdded": 3, "totalLinesRemoved": 1, "totalAPIDuration": 1200,
         "modelUsage": {"claude-test-1": {"inputTokens": 30, "outputTokens": 15, "cacheReadInputTokens": 300}}},
        {"type": "file-history-snapshot", "messageId": "u2", "isSnapshotUpdate": False,
         "snapshot": {"timestamp": t % 10, "trackedFileBackups": {"a.py": {}}}},
    ]


def transcript_pending() -> list[dict]:
    t = "2026-01-02T09:00:%02dZ"
    return [
        _user("p1", "Delete the build folder", t % 1),
        _asst("pa1", "pm1", [{"type": "text", "text": "I will remove it."},
                              {"type": "tool_use", "id": "pt1", "name": "Bash",
                               "input": {"command": "rm -rf build", "description": "Remove build folder"}}], t % 2, stop="tool_use"),
    ]


def record(sid, cid, cwd, title, **extra):
    base = {"recordKind": "ccd", "sessionId": sid, "cliSessionId": cid, "cwd": cwd, "originCwd": cwd,
            "title": title, "titleSource": "auto", "model": "claude-test-1", "effort": "medium",
            "permissionMode": "default", "isArchived": False, "createdAt": 1767261600000,
            "lastActivityAt": 1767261700000, "lastFocusedAt": 1767261800000, "completedTurns": 3,
            "remoteMcpServersConfig": [{"name": "Docs", "url": "https://example.com/mcp", "tools": [{}, {}]}],
            "postTurnSummary": {"status_category": "completed", "status_detail": "Wrote hello()", "needs_action": ""},
            "interruptedAwaitingPerson": None}
    base.update(extra)
    return base


@pytest.fixture()
def fake_env(tmp_path, monkeypatch):
    """Build the synthetic data folder and point the CLI at it. Returns useful paths."""
    data, home, logs, state = tmp_path / "Claude", tmp_path / "dot-claude", tmp_path / "logs", tmp_path / "state"
    proj_a, proj_b = tmp_path / "work" / "alpha", tmp_path / "work" / "beta"
    for d in (data, home / "projects", home / "sessions", logs, state, proj_a, proj_b):
        d.mkdir(parents=True)
    sdir = data / "claude-code-sessions" / ACCOUNT / ORG
    sdir.mkdir(parents=True)
    (sdir / "waiting-input").mkdir()
    (sdir / "deleted_dddddddd-0000-4000-8000-00000000000d").write_text("deleted", encoding="utf-8")
    recs = [
        record(S1, C1, str(proj_a), "Hello function", sourceBranch="main"),
        record(S2, C2, str(proj_b), "Cleanup build", lastActivityAt=1767348000000, createdAt=1767347000000,
               postTurnSummary={"status_category": "blocked", "status_detail": "Waiting", "needs_action": "Approve rm"}),
        record(S3, C3, str(proj_a), "Old archived work", isArchived=True, lastActivityAt=1767000000000,
               forkedFromSessionId=S1),
    ]
    for r in recs:
        (sdir / f"{r['sessionId']}.json").write_text(json.dumps(r), encoding="utf-8")
    (sdir / "scheduled-tasks.json").write_text(json.dumps({"scheduledTasks": [{"id": "st1", "name": "Nightly"}]}), encoding="utf-8")
    for cid, cwd, rows in ((C1, proj_a, transcript_one()), (C2, proj_b, transcript_pending()), (C3, proj_a, [])):
        pdir = home / "projects" / slug(str(cwd))
        pdir.mkdir(parents=True, exist_ok=True)
        with open(pdir / f"{cid}.jsonl", "w", encoding="utf-8", newline="\n") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            if cid == C1:
                fh.write('{"type": "assistant", "uuid": "half')  # a line still being written
    (home / "sessions" / "4242.json").write_text(json.dumps(
        {"pid": 4242, "sessionId": C2, "hostSessionId": S2, "status": "busy", "cwd": str(proj_b)}), encoding="utf-8")
    old = time.time() - 120
    os.utime(home / "projects" / slug(str(proj_b)) / f"{C2}.jsonl", (old, old))
    (data / "claude_desktop_config.json").write_text(json.dumps({"preferences": {"epitaxyPrefs": {
        "starred-local-code-sessions": [S1],
        "dframe-code-sections": {f"{ACCOUNT}/{ORG}": {"sections": [
            {"id": "pinned", "kind": "pinned", "name": "", "order": 0, "sortBy": "recency", "ascending": False, "collapsed": False, "shown": True}]}},
        "desktop-frame.paneStore.v1": {"state": {"rowSplit": 0.5, "extraPanesByMode": {}, "lastPrimaryCodeSession": {"id": S1}}},
    }}}), encoding="utf-8")
    (data / "config.json").write_text(json.dumps({"oauth:tokenCache": "SECRET-DO-NOT-READ"}), encoding="utf-8")
    (data / "ccd-session-presets.json").write_text(json.dumps({"byAccount": {ACCOUNT: {"presets": [
        {"id": "p1", "name": "alpha", "target": {"kind": "local", "cwd": str(proj_a)},
         "settings": {"modelId": "claude-test-1", "effort": "medium", "worktree": False}, "lastUsedAt": 1767261600000}]}}}), encoding="utf-8")
    (data / "window-state.json").write_text(json.dumps({"x": 0, "y": 0, "width": 1200, "height": 800, "isMaximized": False, "isFullScreen": False}), encoding="utf-8")
    (logs / "main.log").write_text("2026-01-01 10:00:00 [info] started\n2026-01-01 10:00:01 [warn] slow\n", encoding="utf-8")
    (logs / "in-app-browser.log").write_text("2026-01-01 10:00:02 [warn] console warning\n2026-01-01 10:00:03 [error] boom\n", encoding="utf-8")
    (proj_a / "a.py").write_text("def hello():\n    return 'hello'\n", encoding="utf-8")
    (proj_a / "sub").mkdir()
    (proj_a / "sub" / "b.txt").write_text("b\n", encoding="utf-8")
    (proj_a / ".claude").mkdir()
    (proj_a / ".claude" / "launch.json").write_text(json.dumps({"version": "0.0.1", "configurations": [
        {"name": "web", "runtimeExecutable": "npm", "runtimeArgs": ["run", "dev"], "port": 3000}]}), encoding="utf-8")
    (proj_a / "CLAUDE.md").write_text("# Rules\nBe brief.\n", encoding="utf-8")
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    env = {"CLAUDE_DESKTOP_DATA_DIR": str(data), "CLAUDE_DESKTOP_LOGS_DIR": str(logs), "CLAUDE_CONFIG_DIR": str(home),
           "CLI_ANYTHING_CLAUDE_DESKTOP_STATE_DIR": str(state)}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from cli_anything.claude_desktop.plat import get_backend
    get_backend(refresh=True)
    return {"data": data, "home": home, "logs": logs, "state": state, "proj_a": proj_a, "proj_b": proj_b,
            "env": env, "sdir": sdir}


@pytest.fixture()
def force_os(monkeypatch):
    """Force a platform backend: force_os('windows')."""
    def _force(name: str):
        monkeypatch.setenv("CLI_ANYTHING_CLAUDE_DESKTOP_PLATFORM", name)
        from cli_anything.claude_desktop.plat import get_backend
        return get_backend(refresh=True)
    yield _force
    monkeypatch.delenv("CLI_ANYTHING_CLAUDE_DESKTOP_PLATFORM", raising=False)
    from cli_anything.claude_desktop.plat import get_backend
    get_backend(refresh=True)
