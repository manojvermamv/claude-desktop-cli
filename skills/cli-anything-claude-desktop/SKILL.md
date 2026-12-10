---
name: "cli-anything-claude-desktop"
description: "Read and drive Claude Desktop's Code mode from the command line: list and search sessions, read conversations and tool calls, copy and export transcripts, view diffs and terminal output, check pending approvals, and send prompts or shortcuts through UI automation. Works on macOS, Windows and Linux; does not use the claude CLI."
---

# cli-anything-claude-desktop

Command-line access to the Code mode of the Claude Desktop app.

## Install

```bash
pip install -e claude-desktop/agent-harness          # read commands
pip install -e "claude-desktop/agent-harness[ui]"    # plus [UI automation] commands
```

Needs Python 3.10+, Claude Desktop's local data, `git` for diffs, `gh` for pull requests.

## Rules for agents

1. Always pass `--json`. Success is `{"ok": true, "command", "os", "data"}`; failure is
   `{"ok": false, "error": {"code", "message", "os", "hint"}}` with a non-zero exit code.
2. Pick a session with `-s <id | id prefix | title text | latest>`, or run `sessions use <id>` once.
3. Prefer read commands. They use local files and never touch the app window.
4. Commands marked **UI** below send keyboard input to the app window. Run them with
   `--dry-run` first to see the exact steps. After a real run, confirm the effect with a read
   command (`chat read`, `sessions show`).
5. Commands marked **N/A** always fail with exit code 3 and a hint that says where to click.
   Commands marked **HUMAN** always fail with exit code 4: approving tools and choosing a
   permission mode are for a person.
6. `git push`, `git pr-create` and `changes discard` need `--yes`. Ask the user first.
7. Exit codes: 0 ok, 1 error, 2 usage / confirmation needed, 3 not automatable, 4 human only, 5 timeout.
8. UI commands refuse to send keys when permission is missing (`ui_permission_missing`), when Claude
   Desktop is not frontmost (`app_not_frontmost`), or when the pointer is in a screen corner
   (`ui_failsafe`). `chat send` also checks that the exact prompt was recorded and fails with
   `prompt_not_delivered` otherwise; read `error.details.recorded_instead` and tell the user. Do not
   blindly retry a failed send: look at the session first. Other UI commands return `"verified": null`.
9. Before typing and before Enter, the CLI (macOS) checks keyboard focus and stops with
   `composer_not_focused` when a page, or a field of a web page or frame in the Browser pane, has it (close the
   Browser pane with `browser pane`, then retry). If `chat send` fails with `prompt_not_delivered`,
   stop and tell the user. Never combine `--wait` with `--no-verify`. `chat send --wait` fails with
   `no_reply` when the turn ended without an answer. `chat queue-add` returns `verified: null`,
   `delivered: "unknown"` when the files do not show the message: the app may still hold it, so do
   NOT send it again before looking. `chat slash` / `chat compact` are confirmed only when
   `verified` is true (`command_recorded`).
10. In `approvals list`, only `pending` entries with `state: awaiting_approval` are waiting on a person.
   `unresolved` entries belong to sessions that are archived, not running or idle.
11. To start a session in a folder: `sessions new --folder <dir> --prompt "..."` (or `--project <name>`,
   `--preset <name>`; `sessions workspaces` lists the choices). It returns `session_id`. Without `--prompt`
   it is a draft (`draft: true`): no session exists until a first message is sent.
12. When `sessions status` says `needs_input`, read `needs_input_reasons`. `tool_approval` is in
   `approvals list`. `workspace_trust` and `app_dialog_or_unknown` mean the app shows a dialog: read it with
   `window dialogs` (macOS) or save `window screenshot -o x.png`, and tell the user. Never answer a trust,
   permission or model-safeguard dialog yourself.
13. A send stops with `blocked_by_dialog` when the app shows a dialog (for example "Trust this workspace?",
   which Claude Desktop can show even when `workspace_trusted` is true): tell the user, let them answer it, then
   run the command again. A send stops with `composer_not_empty` when the message box holds text and with
   `paste_not_applied` when the paste did not arrive. Read the box with `chat composer --no-focus`, empty it with
   `chat clear-composer`, then send once. After any error whose `details.typed` is true and `details.sent`
   is false, clear the box before retrying.
14. `cost_usd: null` / `cost_known: false` means unknown, not free. `sessions usage --total` adds up all sessions.
15. After a Claude Desktop update, or when results look wrong, run `app compat`. `result: fail` lists the checks
   that failed and the commands they affect. Run `app compat --fix` once: it repairs renamed record fields and a
   renamed message box in the CLI's own overrides file. If a check still fails, do not use the affected commands
   and tell the user. Shortcuts are not covered: when a UI command has no effect, ask the user for the new key and
   run `shortcuts set <name> <combo>`.

## Common workflows

```bash
# find what needs attention
cli-anything-claude-desktop --json sessions list --status needs_input
cli-anything-claude-desktop --json approvals list

# read a conversation
cli-anything-claude-desktop --json chat turns -s latest
cli-anything-claude-desktop --json chat read -s latest --offset 0 --limit 20
cli-anything-claude-desktop --json chat tool 3 -s latest          # expand a tool call

# copy and export
cli-anything-claude-desktop --json chat copy-message last-assistant -s latest
cli-anything-claude-desktop --json chat copy-code 1 -s latest
cli-anything-claude-desktop --json chat export -s latest -o transcript.md

# review code changes
cli-anything-claude-desktop --json changes files -s latest
cli-anything-claude-desktop --json changes diff -s latest --path src/app.py

# send a prompt (UI automation) and wait for the reply
cli-anything-claude-desktop --json --dry-run chat send -s <id> "run the tests"
cli-anything-claude-desktop --json chat send -s <id> "run the tests" --wait 300
```

## Command reference

Route: FILE = local files / app state / logs / git (no window needed); LINK = deep link;
OS = opens another program; UI = UI automation; N/A = not automatable; HUMAN = human only.

| Command | Route | What it does |
|---|---|---|
| `app compat` | FILE | Check after an app update that everything the CLI relies on is still there; `--fix` repairs what it can (`--save-baseline`, `--strict`, `--problems`, `--reset-fixes`). |
| `app doctor` | FILE | Check what works on this machine, and which program needs the input and screenshot grants (`--request-permission`, `--open-settings`). |
| `app focus` | FILE | Bring the Claude Desktop window to the front. |
| `app info` | FILE | Install state, version, OS support and data paths. |
| `app launch` | FILE | Start Claude Desktop (or bring it forward). |
| `app logs` | FILE | Tail an app log (main.log, in-app-browser.log, mcp.log, ...). |
| `app paths` | FILE | Every path this CLI reads, for this OS. |
| `approvals always-allow` | HUMAN | Always allow a tool. |
| `approvals approve` | HUMAN | Approve a tool request. |
| `approvals deny` | N/A | Deny a tool request. |
| `approvals history` | FILE | Past permission decisions recorded on tool results. |
| `approvals list` | FILE | Tool calls that have no result yet in live sessions - the ones likely waiting on you. |
| `approvals show` | FILE | Tool-call details for an approval request (input, result, decision). |
| `browser console` | FILE | Console output of the in-app browser (from in-app-browser.log). |
| `browser dev-servers` | FILE | Dev servers configured for the project (.claude/launch.json). |
| `browser history` | FILE | Pages and actions the session performed in the Browser pane. |
| `browser navigate` | N/A | Navigate the Browser pane to a URL. |
| `browser network` | FILE | Network requests the session read from the Browser pane. |
| `browser pane` | UI | Toggle the Browser pane. |
| `browser reload` | N/A | Reload the page. |
| `browser screenshot` | N/A | Capture a screenshot of the page in the Browser pane (for the app window: `window screenshot`). |
| `browser screenshots` | FILE | Screenshots the Browser pane saved for this session. |
| `browser select-element` | UI | Start element selection in the Browser pane. |
| `changes accept` | HUMAN | Accept a proposed edit. |
| `changes comment` | N/A | Comment on a diff line. |
| `changes diff` | FILE | The diff the Changes pane shows. |
| `changes discard` | FILE | Discard uncommitted changes to tracked files (revert). |
| `changes files` | FILE | Changed files with added / removed line counts. |
| `changes pane` | UI | Toggle the Changes (diff) pane. |
| `chat accept-suggestion` | UI | Accept the suggested prompt in an empty prompt box. |
| `chat attach` | N/A | Attach a file or image to an existing session (new session: `sessions new --file`). |
| `chat clear-composer` | UI | Empty the message box (unsent text only). |
| `chat composer` | UI | Read the unsent text in the message box; `--no-focus` presses no key. |
| `chat checkpoints` | FILE | File checkpoints that Rewind can restore. |
| `chat code-blocks` | FILE | List code blocks in the conversation. |
| `chat compact` | UI | Compact the session (sends /compact). |
| `chat copy-code` | FILE | Copy a code block to the clipboard (Copy code). BLOCK is 1-based; -1 is the last. |
| `chat copy-message` | FILE | Copy one message's text to the clipboard (Copy message). |
| `chat copy-transcript` | FILE | Copy the whole transcript to the clipboard. |
| `chat edit` | N/A | Edit a sent message. |
| `chat effort` | UI | Open the effort (thinking) menu; --item N picks an entry. |
| `chat export` | FILE | Export the transcript to a file (same as 'sessions export'). |
| `chat feedback` | N/A | Rate a response. |
| `chat find` | FILE | Find text inside a session (Find in window). |
| `chat fork-from` | N/A | Fork the session from a message. |
| `chat mention` | UI | Send a prompt that @-mentions a file. |
| `chat model` | UI | Open the model menu; --item N picks an entry. |
| `chat permission-mode` | UI | Show the current permission mode and open the mode menu. Picking an entry is left to you. |
| `chat plan-mode` | UI | Open the permission mode menu so you can choose Plan. |
| `chat prompts` | FILE | Index of your prompts (jump to next / previous prompt). |
| `chat queue` | FILE | Messages queued while Claude was busy, and the queue history. |
| `chat queue-add` | UI | Queue a message while Claude is working (the app's queue key), then confirm it was queued. |
| `chat queue-remove` | N/A | Discard a queued message. |
| `chat read` | FILE | Read the conversation in order (scroll with --offset/--limit/--tail/--reverse). |
| `chat retry` | N/A | Retry a response. |
| `chat rewind` | N/A | Rewind the session to an earlier message. |
| `chat send` | UI | Send a prompt to a session. If Claude is busy the app queues it. |
| `chat show` | FILE | Show one message in full (index, negative index, uuid, last, last-user, last-assistant). |
| `chat slash` | UI | Run a slash command, for example: chat slash compact, chat slash code-review. |
| `chat stop` | UI | Stop / interrupt Claude's response. |
| `chat thinking` | FILE | Thinking blocks of a message (Thinking view). |
| `chat tool` | FILE | Expand one tool call: input, result, permission decision. |
| `chat tools` | FILE | List tool calls (collapsed view). |
| `chat turns` | FILE | One row per prompt with Claude's full reply to it (what the app shows per turn). |
| `chat view-mode` | UI | Cycle the transcript view (Normal, Thinking, Verbose). |
| `chat wait` | FILE | Wait until Claude has finished replying, then return the reply. |
| `connectors list` | FILE | MCP servers / connectors configured for a session, and which ones it actually called. |
| `connectors log` | FILE | Tail of the MCP log. |
| `files copy-path` | FILE | Copy a file's absolute path, relative path or filename. |
| `files edit` | N/A | Edit a file in the Files pane. |
| `files open` | OS | Open a file in an editor (Open in). |
| `files read` | FILE | Read a file from the session folder. |
| `files reveal` | OS | Show a file in Finder / Explorer / the file manager. |
| `files tree` | FILE | File tree of the session folder (Files pane). |
| `git branches` | FILE | Current branch and local branches. |
| `git commit` | FILE | Commit changes in the session folder. |
| `git log` | FILE | Recent commits. |
| `git pr-auto-fix` | N/A | Turn PR auto-fix or auto-merge on. |
| `git pr-create` | FILE | Create a pull request with the GitHub CLI. |
| `git pr-status` | FILE | Pull request and CI status for the current branch. |
| `git push` | FILE | Push the current branch. |
| `git status` | FILE | Branch, ahead / behind and changed files. |
| `git worktrees` | FILE | Git worktrees of the session's repository. |
| `notifications list` | FILE | Sessions that want attention: waiting for input or approval, or failed. |
| `project info` | FILE | What the app finds in the session's folder (git, CLAUDE.md, dev servers, memory). |
| `project instructions` | FILE | Project instructions (CLAUDE.md) for the session's folder. |
| `project memory` | FILE | Memory files for the session's project (Environment card > Memory). |
| `sessions archive` | N/A | Archive a session. |
| `sessions artifacts` | FILE | Artifacts the session published (Artifacts pane). |
| `sessions close` | UI | Close the session view (the session itself is kept). |
| `sessions copy` | FILE | Copy a session's id, link or info to the clipboard. |
| `sessions current` | FILE | Show the session remembered by 'sessions use'. |
| `sessions delete` | N/A | Delete a session. |
| `sessions deleted` | FILE | Ids of sessions that were deleted (tombstones left by the app). |
| `sessions export` | FILE | Export a session transcript to a file. |
| `sessions fork` | N/A | Fork a session into a new one. |
| `sessions lineage` | FILE | Where a session came from: fork source, starting session, earlier titles, children. |
| `sessions link` | FILE | Print the deep link that opens a session in the app. |
| `sessions list` | FILE | Browse, search, filter, sort and group sessions. |
| `sessions mark-unread` | N/A | Mark a session unread. |
| `sessions move` | N/A | Move a session to a sidebar section. |
| `sessions new` | LINK + UI | Open the new-session screen in a folder (`--folder`), project (`--project`) or saved environment (`--preset`); optionally attach files and send the first prompt. |
| `sessions next` | UI | Go to the next session. |
| `sessions pin` | N/A | Pin a session. |
| `sessions presets` | FILE | Saved environments offered on the new-session screen. |
| `sessions previous` | UI | Go to the previous session. |
| `sessions projects` | FILE | Project folders that have sessions (the sidebar's folder grouping). |
| `sessions redo` | FILE | Redo a 'sessions undo' (CLI state only). |
| `sessions remote-control` | N/A | Turn Remote Control on or off. |
| `sessions rename` | N/A | Rename a session. |
| `sessions search` | FILE | Search the text of every session's conversation. |
| `sessions sections` | FILE | Sidebar sections with their sort and visibility (read from app preferences). |
| `sessions show` | FILE | Full details of one session. |
| `sessions status` | FILE | Status of one session; for needs_input the reasons and since when (`--dialogs` adds what the window shows). |
| `sessions switch` | LINK | Open a session in the app window. |
| `sessions unarchive` | N/A | Unarchive a session. |
| `sessions undo` | FILE | Go back to the previously selected default session (CLI state only). |
| `sessions unpin` | N/A | Unpin a session. |
| `sessions usage` | FILE | Cost, tokens and context size of a session; `--total` adds up all sessions. Unknown is null, not 0. |
| `sessions workspaces` | FILE | Folders a session can start in: projects, saved environments, trusted folders. |
| `sessions use` | FILE | Remember a session as the default for later commands (CLI state only). |
| `shortcuts list` | FILE | Code-mode keyboard shortcuts for this OS. |
| `shortcuts menu` | N/A | Click a menu-bar item. |
| `shortcuts palette` | N/A | Open the command palette. |
| `shortcuts press` | UI | Send a named shortcut to the app. |
| `shortcuts reset` | FILE | Go back to the default key for one shortcut, or all. |
| `shortcuts set` | FILE | Use another key for a named shortcut after an app update moved it. |
| `shortcuts show` | UI | Open the app's own keyboard-shortcuts panel. |
| `side-chat ask` | UI | Open a side chat and ask a question. The answer is not added to the main thread. |
| `side-chat close` | UI | Close the focused side chat pane. |
| `side-chat list` | FILE | Side chats and other sessions started from this one, with how they relate to it. |
| `side-chat open` | UI | Open a side chat on a session. |
| `tasks background` | FILE | Background tasks: subagents, background commands, workflows. |
| `tasks plan` | FILE | The plan shown in the Plan pane. |
| `tasks scheduled` | FILE | Scheduled tasks (routines) saved by the app. |
| `tasks stop` | N/A | Stop a background task. |
| `tasks subagents` | FILE | Subagent transcripts stored for the session. |
| `tasks todos` | FILE | The task list shown under the latest message. |
| `terminal clear` | N/A | Clear the terminal. |
| `terminal commands` | FILE | Shell commands the session ran. |
| `terminal new-tab` | N/A | Open a new terminal tab. |
| `terminal output` | FILE | Output of one command (INDEX from 'terminal commands'; -1 is the last). |
| `terminal pane` | UI | Toggle the terminal pane. |
| `window close-pane` | UI | Close the focused pane. |
| `window full-screen` | N/A | Toggle full screen. |
| `window leave-split` | UI | Take the focused session out of split view. |
| `window pop-out` | N/A | Open a session in its own window. |
| `window resize-pane` | N/A | Resize a pane. |
| `window side-panel` | N/A | Show or hide the side panel. |
| `window simulator` | N/A | Open the iOS Simulator pane. |
| `window split` | N/A | Open a session in split view. |
| `window dialogs` | OS | Dialogs and prompts on screen: text, buttons, choices (macOS, read-only). |
| `window find` | OS | Find text visible in the app window (macOS, read-only). |
| `window screenshot` | OS | Save a PNG of the app window. |
| `window state` | FILE | Window bounds, maximized / full-screen flags and pane layout (from app state files). |

## Platform notes

- Shortcuts are stored in macOS notation and translated: Cmd -> Ctrl, Cmd+Option -> Alt, Cmd+Ctrl -> Ctrl+Alt on Windows and Linux.
- macOS UI automation needs Accessibility permission for the terminal running the CLI.
- Linux UI automation needs X11. On Wayland without XWayland the UI commands fail with `ui_unsupported`.
- Linux has only a beta build of Claude Desktop. Read commands still work on any copied data folder.
- Session status `unread` is not available: the app keeps read marks outside the files this CLI reads.
