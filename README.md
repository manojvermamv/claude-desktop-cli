<div align="center">

# Claude Desktop CLI

### Read and drive Claude Desktop's Code mode from the command line.

146 commands for you, your scripts and your AI agents. No `claude` CLI needed.

![commands](https://img.shields.io/badge/commands-146-6f42c1)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?logo=python&logoColor=white)
![Platforms](https://img.shields.io/badge/platforms-macOS%20%7C%20Windows%20%7C%20Linux-2ea44f)
![JSON](https://img.shields.io/badge/output---json%20everywhere-2ea44f)
![Tests](https://img.shields.io/badge/tests-213%20passed%20on%20macOS-2ea44f)
[![CI](https://github.com/manojvermamv/claude-desktop-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/manojvermamv/claude-desktop-cli/actions/workflows/ci.yml)
![Status](https://img.shields.io/badge/status-early%20release-orange)
![License](https://img.shields.io/badge/license-MIT-blue)

[Why](#why) · [Quick start](#quick-start) · [What you can do](#what-you-can-do) · [Commands](#command-groups) · [Prompts for AI agents](#prompts-for-ai-agents) · [Platforms](#platform-support) · [Known limits](#known-limits)

</div>

---

## Why

Claude Desktop's Code mode keeps your sessions, conversations, tool calls and diffs inside the app window. To check on five sessions you click through five sessions.

**This tool reads the same data straight from the app's local files and gives it to you as text or JSON:**

```bash
$ cli-anything-claude-desktop sessions list --status needs_input
$ cli-anything-claude-desktop approvals list
$ cli-anything-claude-desktop chat turns -s latest --json
```

<table>
<tr>
<td width="33%" valign="top">

**📖 Reads without the window**<br>
Sessions, conversations, tool calls, diffs, terminal output and usage come from local files. Most commands work with the app closed.

</td>
<td width="33%" valign="top">

**🧠 Agent-ready**<br>
Every command has `--json` with one fixed shape, clear error codes and exit codes. A ready-made SKILL.md teaches agents the tool.

</td>
<td width="33%" valign="top">

**🖥️ Cross-platform**<br>
Same commands and same JSON on macOS, Windows and Linux. Shortcuts switch between Cmd and Ctrl for you.

</td>
</tr>
<tr>
<td width="33%" valign="top">

**🔒 Safe by default**<br>
Never writes to the app's data. Never opens credential files. Push and discard need `--yes`. Approving a tool request stays with a person.

</td>
<td width="33%" valign="top">

**🎯 Honest about limits**<br>
Actions that cannot be scripted still have a command. It fails with a clear message that says where to click, never a silent no-op.

</td>
<td width="33%" valign="top">

**⌨️ Interactive too**<br>
Run it with no arguments for a prompt (REPL) with history. Add `--dry-run` to see key presses before any are sent.

</td>
</tr>
</table>

> [!NOTE]
> This is an unofficial community project. It is not made, endorsed or supported by Anthropic.
> "Claude" is a trademark of Anthropic. The app's file formats are internal and can change with any update.

> [!WARNING]
> Early release. Reading commands are tested against a real install on macOS. The commands that
> press keys in the app window are tested in dry-run only, and Windows and Linux have not been
> run on real machines yet. See [Known limits](#known-limits).

---

## At a glance

| | Count |
|---|---|
| Commands | **146** in 17 groups |
| Local files, logs, git or a hand-off to the OS (no key presses) | **81** |
| Keyboard automation of the app window | **27** |
| Not automatable (fail with a clear message) | **35** |
| Human only (permission decisions) | **3** |
| Code-mode actions mapped in [EXPLORATION.md](EXPLORATION.md) | **113** |

---

## Quick start

**Needs:** Python 3.10+, Claude Desktop, `git` (for diffs), `gh` (only for pull requests).

It is not on PyPI yet. Install from a clone:

```bash
git clone https://github.com/manojvermamv/claude-desktop-cli
cd claude-desktop-cli
pip install -e claude-desktop/agent-harness
cli-anything-claude-desktop app doctor
```

`app doctor` tells you what works on your machine. Then try:

```bash
cli-anything-claude-desktop sessions list
cli-anything-claude-desktop chat turns -s latest
cli-anything-claude-desktop                      # interactive prompt (REPL)
```

For the commands that press keys in the app window, install the extra:

```bash
pip install -e "claude-desktop/agent-harness[ui]"
```

---

## What you can do

| I want to... | Command |
|---|---|
| See all sessions, grouped by project | `sessions list --group-by project` |
| Find sessions that are waiting on me | `sessions list --status needs_input` |
| Read a conversation, prompt by prompt | `chat turns -s <session>` |
| Page through a long conversation | `chat read -s <session> --offset 0 --limit 20` |
| Search inside a conversation | `chat find "text" -s <session>` |
| See what a tool call did | `chat tools -s <session>`, then `chat tool 3 -s <session>` |
| Copy the last reply | `chat copy-message last-assistant -s <session>` |
| Copy a code block | `chat copy-code 1 -s <session>` |
| Save a transcript | `chat export -s <session> -o transcript.md` |
| See changed files and the diff | `changes files -s <session>`, `changes diff -s <session>` |
| See which tool requests are pending | `approvals list` |
| See shell commands a session ran | `terminal commands -s <session>` |
| See pages opened in the Browser pane | `browser history -s <session>` |
| See the task list and background work | `tasks todos -s <session>`, `tasks background -s <session>` |
| Check cost and token use | `sessions usage -s <session>` |
| Start a session in a folder or project | `sessions new --folder ~/code/app --prompt "audit this"`, `sessions new --project app` |
| See where a session can start | `sessions workspaces` |
| Find out why a session waits | `sessions status -s <session> --dialogs` |
| Read the dialog the app is showing | `window dialogs` |
| Show a person what is on screen | `window screenshot -o window.png` |
| Read or empty the message box | `chat composer --no-focus`, `chat clear-composer -s <session>` |
| Check the CLI still fits after an app update | `app compat` |
| Repair what an update changed | `app compat --fix`, `shortcuts set toggle-diff cmd+shift+g` |
| Total cost over all sessions | `sessions usage --total` |
| Send a prompt (key presses) | `chat send -s <session> "run the tests" --wait 300` |
| Preview key presses without sending | `--dry-run chat send -s <session> "hello"` |

`<session>` can be a full id, the start of an id, part of the title, or `latest`. Run `sessions use <session>` once to set a default and drop `-s`.

---

## How commands reach the app

Every command's `--help` shows which route it uses.

| Tag in `--help` | What it means | Needs the app window? |
|---|---|---|
| *(no tag)* | Reads local files, logs, or runs `git` / `gh` | No |
| `[deep link]` | Opens a `claude://` link | Yes |
| `[UI automation]` | Focuses the app and sends keyboard shortcuts | Yes, plus the `ui` extra |
| `[not automatable]` | The action exists in the app but cannot be scripted. Fails with exit code 3 and tells you where to click. | - |
| `[human only]` | A permission decision (approving a tool, accepting an edit). Fails with exit code 4 on purpose. | - |

---

## Command groups

155 commands in 17 groups. Run `cli-anything-claude-desktop <group> --help` for details.

| Group | Covers |
|---|---|
| `app` | Install check, compatibility check after an app update, paths, logs, launch, focus |
| `sessions` | List, search, filter, show, status (with the reason for a wait), usage, export, switch, new (in a folder, project or saved environment), workspaces |
| `chat` | Read, find, copy, export, tool calls, send, stop, model, effort, read and clear the message box |
| `side-chat` | Open, ask, close, list related sessions |
| `approvals` | Pending requests, details, past decisions |
| `changes` | Changed files, diff, discard |
| `files` | File tree, read, copy path, open in editor |
| `terminal` | Commands a session ran and their output |
| `browser` | Pages opened, console, network, screenshots, dev servers |
| `git` | Status, branches, log, worktrees, commit, push, pull requests |
| `tasks` | Task list, plan, background tasks, subagents, scheduled tasks |
| `connectors` | Connector (MCP) calls and logs |
| `notifications` | Sessions that need attention |
| `shortcuts` | Shortcut table per OS, press a shortcut, set another key for a moved shortcut |
| `window` | Window state, screenshot, dialogs on screen, find visible text, close pane, leave split view |
| `project` | Project info, instructions, memory |
| `repl` | Interactive prompt (also the default with no arguments) |

Full list with one line per command: [SKILL.md](skills/cli-anything-claude-desktop/SKILL.md).

---

## What the CLI checks before pressing keys

Commands tagged `[UI automation]` stop with a clear error, and send nothing, when:

| Check | Error code |
|---|---|
| macOS has not granted Accessibility permission to the program running the command | `ui_permission_missing` |
| Claude Desktop is not the frontmost app (macOS) | `app_not_frontmost` |
| The mouse pointer is in a screen corner (the input library's emergency stop); checked before the first key | `ui_failsafe` |
| The message box already holds text (macOS; pass `--append` to add to it) | `composer_not_empty` |
| After the paste the message box does not hold the text (macOS); Enter is not pressed | `paste_not_applied` |
| The window shows a dialog that takes the keyboard, such as "Trust this workspace?" (macOS) | `blocked_by_dialog` |

Commands that type into the message box first press the app's own "Focus the message box" shortcut (`Cmd+Shift+H`, `Ctrl+Shift+H` on Windows and Linux), because opening a session does not move keyboard focus away from the Browser address bar or the Terminal pane.

`chat send` goes further: after sending, it waits for the **exact** prompt to appear in that session's transcript. If something else was recorded, it fails with `prompt_not_delivered` and shows what was recorded instead. With `--wait`, a missing reply is exit code 5, never a success.

An error raised after text was pasted says so and carries `details.typed`, `details.sent` and `details.steps_done`; run `chat clear-composer` before retrying.

Other key-press commands return `"verified": null`: the keys were sent, but the CLI cannot confirm the effect from files.

---

## Output and exit codes

Add `--json` anywhere in the command.

```json
{"ok": true, "command": "sessions list", "os": "macos", "data": { ... }}
```

```json
{"ok": false, "command": "sessions show", "os": "macos",
 "error": {"code": "session_not_found", "message": "...", "hint": "..."}}
```

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 1 | Error (see `error.code`) |
| 2 | Wrong usage, or confirmation needed (`--yes`) |
| 3 | Not automatable |
| 4 | Human decision required |
| 5 | Timed out |

---

## Prompts for AI agents

Copy one of these into your agent. Each is short on purpose; the first one teaches the agent the tool.

**Start here (give this once per agent session)**

```text
You have the command `cli-anything-claude-desktop`. Read skills/cli-anything-claude-desktop/SKILL.md first.
Rules: always pass --json; check "ok" and the exit code; prefer read commands; run any [UI automation]
command with --dry-run first; never try to work around exit code 3 (not automatable) or 4 (human only);
ask me before git push, pr-create or changes discard.
```

**Daily overview**

```text
Using cli-anything-claude-desktop, list my Code sessions grouped by project. Tell me which are working,
which need my input, and which failed. For each one that needs input, show the pending tool request.
```

**Summarize a session**

```text
Read session "<title or id>" with `chat turns`. Summarize what was asked, what was done, which files
changed (`changes files`) and what is still open. Quote exact commands it ran from `terminal commands`.
```

**Review code changes**

```text
For session "<title or id>", run `changes files` and `changes diff`. Review the diff for bugs and risky
edits. List findings by file and line. Do not discard, commit or push anything.
```

**Audit tool use**

```text
For session "<title or id>", list every tool call with `chat tools`, expand any Bash, Write or Edit call
with `chat tool <n>`, and check `approvals history`. Flag anything destructive or outside the project folder.
```

**Find something across sessions**

```text
Search all my sessions for "<text>" with `sessions search`, then use `chat find` in each match.
Give me the session, the turn number and a one-line context for every hit.
```

**Export for sharing**

```text
Export session "<title or id>" to ./exports/<title>.md with `chat export`, and copy its first code block
with `chat copy-code 1`. Confirm the file size and that the first prompt appears in the file.
```

**Cost and usage report**

```text
Run `sessions usage` for my 10 most recent sessions. Make a table of session, model, turns, tokens and
cost, sorted by cost. Point out the most expensive one and why.
```

**Watch a running session**

```text
Poll `sessions status -s <id>` every 30 seconds. When it becomes needs_input, show me `approvals list`.
When it becomes idle, show me the last reply with `chat show last-assistant`. Do not approve anything.
```

**Send a prompt and wait (UI automation)**

```text
First run `--dry-run chat send -s <id> "<prompt>"` and show me the steps. If I say go, run it with
`--wait 300`, then confirm with `chat turns` that a new turn appeared with my exact prompt.
```

**Troubleshoot the tool**

```text
Run `app doctor` and `app paths`. Explain in plain words what is missing on this machine and the exact
fix for each item. Then run `app logs -n 30` and point out any errors.
```

---

## Platform support

| OS | Official app build | Unit tests | Real end-to-end run |
|---|---|---|---|
| macOS | Yes | Passed locally and in CI | Yes (read side; see [Known limits](#known-limits)) |
| Windows | Yes | Passed in CI (GitHub Actions) | No |
| Linux | Beta (.deb / apt) | Passed in CI (GitHub Actions) | No |

| | macOS | Windows | Linux |
|---|---|---|---|
| App data | `~/Library/Application Support/Claude` | `%APPDATA%\Claude` | `~/.config/Claude` |
| Shortcut key | Cmd | Ctrl | Ctrl |
| Clipboard | `pbcopy` / `pbpaste` | PowerShell | `wl-copy`, `xclip` or `xsel` |
| UI automation needs | Accessibility permission for your terminal | Same privilege level as the app | X11 (not plain Wayland) |

If your data is somewhere else, set `CLAUDE_DESKTOP_DATA_DIR`, `CLAUDE_DESKTOP_LOGS_DIR` or `CLAUDE_CONFIG_DIR`.

A GitHub Actions workflow ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the tests that need no app on all three systems, on every push and pull request.

---

## Safety

- The CLI never writes to the app's data. Its own state lives in `~/.cli-anything/claude-desktop/state.json`.
- Credential files (sign-in tokens, cookies, key files) are never opened.
- `git push`, `git pr-create` and `changes discard` need `--yes`.
- Approving tool requests and accepting edits are left to a person.

---

## Tests

```bash
cd claude-desktop/agent-harness
pip install pytest
python -m pytest -m "not real_app and not real_display and not needs_clipboard"   # no app needed
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest -v -s                             # full local run
```

Latest result on macOS: **213 passed, 2 skipped**. The two skipped tests press keys in the app window and are opt-in (`CLAUDE_DESKTOP_UI_E2E=1`).

Plan and full results: [TEST.md](claude-desktop/agent-harness/cli_anything/claude_desktop/tests/TEST.md).

---

## Known limits

- **UI automation is only partly proven live, and only on macOS.** Six independent reviews ([v1.0.0](REVIEW.md), [v1.1.0](REVIEW-1.1.0.md), [v1.2.0](REVIEW-1.2.0.md), [v1.3.0](REVIEW-1.3.0.md), [v1.4.0](REVIEW-1.4.0.md), [v1.5.0](REVIEW-1.5.0.md)) ran commands against the real app. These worked live: `sessions switch`, `sessions new`, `sessions next/previous`, `chat send` (exact Unicode prompt, verified, also from Browser address bar, Terminal and Changes focus), `chat stop`, `chat mention`, `chat slash context`, `chat compact`, `chat queue-add` (queued in the app), `chat view-mode`, `side-chat open/close`, `browser select-element`, `window close-pane`, `app focus`, `shortcuts show`, the model and permission menus, and the Changes, Terminal and Browser pane toggles. The rest are dry-run only.
- **v1.6.0 was reviewed live once** ([REVIEW-1.6.0.md](REVIEW-1.6.0.md), app 18.57950.2). The folder link, `--project`, `--prefill`, the message-box commands, the paste check, `window dialogs` on a real trust dialog, `window screenshot`, `app compat` and `shortcuts set` worked. The fixes made after that review (`blocked_by_dialog`, the stricter paste check, `--append` verification, permission-card detection) have not run live.
- **Claude Desktop asks "Trust this workspace?" on its own terms.** `workspace_trusted` comes from Claude Code's record and does not predict the app's dialog. `sessions new --prompt` stops with `blocked_by_dialog` when it appears; a person answers it, then the command is run again.
- **`sessions new --file` is unconfirmed.** The app accepts the parameter, but the live check saw no attachment on the new-session screen.
- **The trust flag is read from `~/.claude.json`**, a file that can also hold account details or an API key. Only `projects.<folder>.hasTrustDialogAccepted` is taken from it.
- **Dialogs are readable only on macOS**, and only with Accessibility permission. Elsewhere `needs_input_reasons` says `app_dialog_or_unknown` and `window screenshot` is the way to look. Trust and model-safeguard choices are never clicked by the CLI.
- **Keyboard focus is checked only on macOS.** Before typing and before every Enter, the CLI reads which control has focus and stops with `composer_not_focused` when it is a page, or a field on a web page (or in a frame of one) in the Browser pane. It cannot tell the message box from another text field of Claude's own interface, and on Windows and Linux it cannot read focus at all. `chat send` still verifies the transcript afterwards.
- **A queued message may be invisible to the CLI.** The app can hold a queued message without writing it to the transcript. `chat queue-add` then returns `verified: null`, `delivered: "unknown"`: look at the app before sending again.
- **`chat compact` may return `verified: null`** while compaction is still running, because the app records the command when it finishes.
- **`chat slash` trusts the transcript's command marker.** A typed prompt that starts with the literal `<command-name>/x</command-name>` text looks the same in the files as a real slash command.
- **`chat effort` did not open the effort menu** in the live check on app 18.57950.1. Treat it as not working there.
- **`shortcuts show` opens a page under Settings** in current app versions. It changes nothing, but be aware of it.
- **Approval history cannot tell "allowed once" from "always allow".** The app's stored value was `user_permanent` for a request that was allowed once.
- **35 actions cannot be scripted** (retry, edit, rewind, fork, rename, archive, delete, deny, attach to an existing session, the Worktree and branch controls and others). Their commands fail with a clear message.
- **Windows and Linux are untested on real machines.** Their file paths come from documentation.
- **The "unread" mark is not available**, and "needs input" is inferred, so it can lag by a few seconds.
- **Cloud and SSH sessions are not listed.**
- **The app's file formats are internal** and can change with any app update. Run `app compat` after an update: it checks the files, the app's links and field names and the message box, and names the commands a change affects. It cannot check keyboard shortcuts. `app compat --fix` repairs a renamed record field or message box by itself; a moved shortcut is set with `shortcuts set`. A change in how transcripts are written, or a removed link, still needs a new CLI release.

Full coverage table (113 actions): [CLAUDE_DESKTOP.md](claude-desktop/agent-harness/CLAUDE_DESKTOP.md).

---

## Project layout

```text
.
├── README.md                     this file
├── LICENSE                       MIT license
├── EXPLORATION.md                map of every Code-mode screen and action
├── skills/cli-anything-claude-desktop/SKILL.md   guide for AI agents, full command list
├── .github/workflows/ci.yml      test matrix: Windows, macOS, Linux
└── claude-desktop/agent-harness/
    ├── setup.py                  package definition
    ├── CLAUDE_DESKTOP.md         design notes and coverage table
    ├── examples/                 small example script
    └── cli_anything/claude_desktop/
        ├── claude_desktop_cli.py all commands
        ├── core/                 sessions, transcripts, git, export
        ├── plat/                 one backend per OS (macOS, Windows, Linux)
        ├── utils/                REPL and app-finding helpers
        └── tests/                unit and end-to-end tests, TEST.md
```

---

## Contributing

Reports from Windows and Linux are the most useful thing right now: run `app doctor` and the test suite, and open an issue with the output. Please remove session titles, folder paths and anything else private first.

## Credits

Built by hand following the HARNESS.md method from [CLI-Anything](https://github.com/HKUDS/CLI-Anything).

## License

[MIT](LICENSE). One file, `utils/repl_skin.py`, comes from CLI-Anything and stays under Apache-2.0; see [NOTICE](NOTICE).
