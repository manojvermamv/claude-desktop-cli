"""Example: print each prompt of the newest session with the size of Claude's reply.

Run:  python examples/review_session.py
Works the same on Windows, macOS and Linux.
"""

import json
import shutil
import subprocess
import sys

CLI = shutil.which("cli-anything-claude-desktop")
BASE = [CLI] if CLI else [sys.executable, "-m", "cli_anything.claude_desktop"]


def call(*args):
    proc = subprocess.run(BASE + ["--json", *args], capture_output=True, text=True, encoding="utf-8")
    out = json.loads(proc.stdout)
    if not out["ok"]:
        raise SystemExit(f"{out['error']['code']}: {out['error']['message']}")
    return out["data"]


if __name__ == "__main__":
    for turn in call("chat", "turns", "-s", "latest")["turns"]:
        print(f"turn {turn['turn']}: {turn['prompt'][:70]!r} -> {len(turn['reply'])} chars, {turn['tool_calls']} tool calls")
