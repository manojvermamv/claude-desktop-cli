# cli-anything-claude-desktop

An agent-native CLI for the **Code mode of the Claude Desktop app**. It reads sessions,
conversations, tool calls, diffs, terminal output and more straight from the app's local
files, and uses UI automation only where no other route exists.

It does **not** use or need the `claude` command-line program.

## Requirements

- Python 3.10+
- Claude Desktop (https://claude.com/download). macOS and Windows have official builds;
  Linux has a beta (.deb / apt, Ubuntu and Debian).
- `git` for the `changes` and `git` groups; `gh` for pull-request commands.
- Optional, only for commands tagged `[UI automation]`: `pip install "cli-anything-claude-desktop[ui]"`
  (pyautogui, pyperclip).

Read commands work without the app running, and even without the app installed if you point
the CLI at a copy of its data.

## Install

```bash
cd claude-desktop/agent-harness
pip install -e .
cli-anything-claude-desktop --help
```

The same commands work in PowerShell, cmd, bash and zsh.

## Use

```bash
cli-anything-claude-desktop app doctor                      # what works on this machine
cli-anything-claude-desktop sessions list --group-by project
cli-anything-claude-desktop sessions use <id-or-title>      # remember a default session
cli-anything-claude-desktop chat turns                      # each prompt with its reply
cli-anything-claude-desktop chat read --offset 20 --limit 20
cli-anything-claude-desktop chat copy-code 1
cli-anything-claude-desktop changes diff --scope uncommitted
cli-anything-claude-desktop approvals list
cli-anything-claude-desktop --json sessions list --status needs_input
cli-anything-claude-desktop --dry-run chat send "run the tests"   # show the key presses only
cli-anything-claude-desktop                                 # REPL
```

- `--json` works before or after the command. Success: `{"ok": true, "command", "os", "data"}`.
  Failure: `{"ok": false, "command", "os", "error": {"code", "message", "os", "hint"}}`.
- `-s/--session` accepts a full id, an id prefix, unique title text, or `latest`.
- Exit codes: 0 ok, 1 error, 2 usage or confirmation needed, 3 not automatable, 4 human decision required, 5 timeout.

## Command reference

146 commands in 16 groups. Global options: `--json`, `-s/--session`, `--project`, `--dry-run`.

| Command | Route | What it does |
|---|---|---|
| `app doctor` | FILE | Check what works on this machine: data, clipboard, git, gh, UI automation. |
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
| `browser screenshot` | N/A | Capture a screenshot. |
| `browser screenshots` | FILE | Screenshots the Browser pane saved for this session. |
| `browser select-element` | UI | Start element selection in the Browser pane. |
| `changes accept` | HUMAN | Accept a proposed edit. |
| `changes comment` | N/A | Comment on a diff line. |
| `changes diff` | FILE | The diff the Changes pane shows. |
| `changes discard` | FILE | Discard uncommitted changes to tracked files (revert). |
| `changes files` | FILE | Changed files with added / removed line counts. |
| `changes pane` | UI | Toggle the Changes (diff) pane. |
| `chat accept-suggestion` | UI | Accept the suggested prompt in an empty prompt box. |
| `chat attach` | N/A | Attach a file or image. |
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
| `chat queue-add` | UI | Queue a message while Claude is working (same input as 'chat send'). |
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
| `sessions new` | UI | Open the new-session screen, optionally pick an environment and send a first prompt. |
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
| `sessions status` | FILE | Status of one session: working, needs_input, failed, idle or archived. |
| `sessions switch` | LINK | Open a session in the app window. |
| `sessions unarchive` | N/A | Unarchive a session. |
| `sessions undo` | FILE | Go back to the previously selected default session (CLI state only). |
| `sessions unpin` | N/A | Unpin a session. |
| `sessions usage` | FILE | Cost, tokens and context size of a session. |
| `sessions use` | FILE | Remember a session as the default for later commands (CLI state only). |
| `shortcuts list` | FILE | Code-mode keyboard shortcuts for this OS. |
| `shortcuts menu` | N/A | Click a menu-bar item. |
| `shortcuts palette` | N/A | Open the command palette. |
| `shortcuts press` | UI | Send a named shortcut to the app. |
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
| `window state` | FILE | Window bounds, maximized / full-screen flags and pane layout (from app state files). |

## Routes

| Tag in `--help` | Meaning |
|---|---|
| (none) | Local files, app state, logs, or `git` / `gh`. No app window needed. |
| `[deep link]` | Opens a `claude://` link through the OS. |
| `[UI automation]` | Focuses the app and sends keyboard shortcuts / pasted text. Needs the `ui` extra. |
| `[not automatable]` | The action exists in the app but has no automatable route. Fails with exit code 3 and tells you where to click. |
| `[human only]` | A permission decision. Fails with exit code 4 on purpose. |

## Per-OS notes

| | macOS | Windows | Linux |
|---|---|---|---|
| App data | `~/Library/Application Support/Claude` | `%APPDATA%\Claude` (Store build: `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude`) | `$XDG_CONFIG_HOME/Claude` or `~/.config/Claude` |
| Transcripts | `~/.claude/projects` | `%USERPROFILE%\.claude\projects` | `~/.claude/projects` |
| Shortcut modifier | Cmd | Ctrl | Ctrl |
| Clipboard | `pbcopy` / `pbpaste` | PowerShell `Set-Clipboard` / `Get-Clipboard` | `wl-copy` / `wl-paste`, or `xclip` / `xsel` |
| UI automation needs | Accessibility permission for your terminal | Same privilege level as the app | X11 session; blocked on Wayland without XWayland |

Overrides: `CLAUDE_DESKTOP_DATA_DIR`, `CLAUDE_DESKTOP_LOGS_DIR`, `CLAUDE_CONFIG_DIR`.

## Safety

- The app's data is never written. The CLI keeps its own state in `~/.cli-anything/claude-desktop/state.json`.
- Credential files (`config.json`, cookies, key files) are never opened.
- `git push`, `git pr-create` and `changes discard` need `--yes`.
- Approving a tool request and choosing a permission mode are left to a person.

## Tests

```bash
pip install pytest
# everything that needs no app and no display (what CI runs)
python -m pytest -m "not real_app and not real_display and not needs_clipboard"
# full local run against the installed command and the real app
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest -v -s
```

See `tests/TEST.md` for the plan and results, and `../../CLAUDE_DESKTOP.md` for the coverage table.
