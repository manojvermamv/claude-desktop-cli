# EXPLORATION.md - Claude Desktop, Code mode

Explored on macOS 26.4.1 (arm64), Claude Desktop 18.35363.2 (`com.anthropic.claudefordesktop`),
bundled Claude Code runtime 2.1.335. Date: 2026-12-09.

## How this map was made (read first)

The brief asked for the app to be driven through UI automation. That was **not possible from
inside this session**: the computer-use tool refuses to grant Claude control of its own
application window ("This can never be granted"). That is a deliberate guardrail, so it was not
worked around with AppleScript or other scripting. The map below was built from four other
sources instead:

1. **Local data** - `~/Library/Application Support/Claude`, `~/.claude`, `~/Library/Logs/Claude` (read-only, structure only; token-bearing keys in `config.json` were never read).
2. **The app's own UI string catalog** - `Claude.app/Contents/Resources/ion-dist.asar` -> `i18n/en-US.json` (49,811 labels). Every label quoted below exists in that file.
3. **Official docs** - `code.claude.com/docs/en/desktop`, `.../desktop-quickstart`, `claude.com/download`.
4. **The app's in-session tools** - live window layout, session list, sidebar sections and session metadata as reported by the running app.

Consequence: labels, features and data formats are confirmed; **exact on-screen positions and
the contents of pop-up menus were not observed**. Items whose only evidence is the string
catalog are marked `(label)`.

## Access-method legend

| Code | Meaning |
|---|---|
| FILE | Read from local session/transcript files. Stable, no app needed. |
| APPDATA | Read from app preference/state files. Stable to read; never written. |
| LOG | Read from app log files. |
| GIT | `git` / `gh` run in the session folder (what the app itself does). |
| LINK | `claude://` deep link opened through the OS. |
| KEY | Keyboard shortcut sent by UI automation (app must be running and focused). |
| UI | Pointer-level UI automation only; no file, link or shortcut route found. |
| HUMAN | Deliberately left to a person (permission decisions). |

## Platform availability

| OS | Official build | Data dir | `~/.claude` | Logs |
|---|---|---|---|---|
| macOS | Yes (universal) | `~/Library/Application Support/Claude` (verified) | verified | `~/Library/Logs/Claude` (verified) |
| Windows | Yes (x64, ARM64, Store) | `%APPDATA%\Claude`; Store build under `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude` (docs name the package; not verified) | `%USERPROFILE%\.claude` | `%APPDATA%\Claude\logs` (not verified) |
| Linux | **Beta** (apt/.deb, Ubuntu and Debian, x64 and arm64). Code tab available. Computer use and dictation not available. | `$XDG_CONFIG_HOME/Claude` or `~/.config/Claude` (not verified) | `~/.claude` | `~/.config/Claude/logs` (not verified) |

Shortcut rule from the docs: on Windows and Linux `Cmd` -> `Ctrl`, `Cmd+Option` -> `Alt`,
`Cmd+Ctrl` -> `Ctrl+Alt`; `Ctrl`-prefixed shortcuts are the same everywhere. Linux global
hotkeys work on X11; Wayland needs the GlobalShortcuts portal, and synthetic input is blocked
on most Wayland compositors.

## Data model (the stable interface)

| What | Where | Notes |
|---|---|---|
| Session record | `<data>/claude-code-sessions/<account>/<org>/local_<uuid>.json` | title, cwd, model, effort, permissionMode, isArchived, createdAt, lastActivityAt, lastFocusedAt, sourceBranch, gitAnchors, postTurnSummary, turnWrapUp, completedTurns, forkedFromSessionId, spawnedFrom, remoteMcpServersConfig, cliSessionId, priorCliSessionIds |
| Deleted marker | same folder, `deleted_<uuid>` | 13-byte tombstone |
| Waiting marker | same folder, `waiting-input/` | empty when nothing waits |
| Transcript | `~/.claude/projects/<cwd-slug>/<cliSessionId>.jsonl` | one JSON record per line: `user`, `assistant` (blocks: text, thinking, tool_use), tool_result inside `user`, `queue-operation`, `mode`, `custom-title`, `cost-state`, `file-history-snapshot`, `system`, `attachment` |
| Per-session extras | `~/.claude/projects/<slug>/<cliSessionId>/` | `subagents/agent-*.jsonl`, `tool-results/*` (large outputs, browser screenshots), `custom-title.json` |
| Live process | `~/.claude/sessions/<pid>.json` | `status` busy/idle, `hostSessionId` -> `local_<uuid>` |
| File checkpoints | `~/.claude/file-history/<cliSessionId>/` | used by Rewind |
| Sidebar prefs | `<data>/claude_desktop_config.json` -> `preferences.epitaxyPrefs` | sections, sort, pins (`starred-local-code-sessions`), project order, pane store, per-folder permission mode |
| Saved environments | `<data>/ccd-session-presets.json` | name, target kind, cwd, model, effort, worktree |
| Scheduled tasks | `<data>/claude-code-sessions/.../scheduled-tasks.json` | |
| Worktrees | `<data>/git-worktrees.json`, `<repo>/.claude/worktrees/` | |
| Window | `<data>/window-state.json` | bounds, maximized, full screen |
| Logs | `main.log`, `in-app-browser.log`, `mcp.log`, `remote-control.log`, `ssh.log` | |
| Deep links | `claude://claude.ai/epitaxy/<sessionId>` (open a session), `claude://code/new?...` (new-session screen; prompt is never auto-sent) | |

Never read: `config.json` keys `oauth:*`, `nonHardwareKey`; `Cookies`; `~/.claude/sessions/*.key`;
`buddy-tokens.json`. The per-process `messagingSocketPath` is an internal protocol and is not used.

## 2A. Known checklist

IDs are used in the coverage table. "OS diff" lists what changes between systems.

### Sessions (S)

| ID | Item | Access | OS diff |
|---|---|---|---|
| S1 | Browse session list (title, folder, last activity) | FILE | data dir path |
| S2 | Search sessions by title / transcript text ("Search sessions", archived searched too) | FILE | none |
| S3 | Filter by status, project, archived ("Filter sessions by status") | FILE | none |
| S4 | Sort (recency, name; ascending) and group ("Group and sort": by project, custom, none) | FILE + APPDATA | none |
| S5 | Pin / unpin ("Drag to pin") - read pins | APPDATA | none |
| S6 | Pin / unpin - change | UI | none |
| S7 | Archive / unarchive ("Archive session?", "Archive anyway") | UI | none |
| S8 | Rename (click title in title bar) | UI | none |
| S9 | Delete ("Delete session with uncommitted changes?") | UI | none |
| S10 | Switch to a session | LINK | `open` / `start` / `xdg-open` |
| S11 | Next / previous session | KEY | Cmd+Shift+] / [ vs Ctrl+Shift+] / [; Ctrl+Tab same |
| S12 | Session status: working, needs input, idle, failed, archived (the app also shows "unread", but that mark is not in the files read here, so the CLI cannot report it; "needs input" is inferred) | FILE | none |
| S13 | Project / folder grouping, custom sections | FILE + APPDATA | none |
| S14 | Close session | KEY | Cmd+W vs Ctrl+W |

### New session (N)

| ID | Item | Access | OS diff |
|---|---|---|---|
| N1 | Open new-session screen | KEY (or LINK `claude://code/new`) | Cmd+N vs Ctrl+N |
| N2 | Choose project folder ("Open folder...") | LINK `claude://code/new?folder=<path>` (also `file=`, `q=`); the native dialog is not needed | none |
| N3 | Model picker | KEY (Cmd+Shift+I, then 1-9) | Ctrl on Win/Linux |
| N4 | Permission mode: Manual, Accept edits, Plan, Auto, Bypass permissions | KEY (Cmd+Shift+M, then 1-9) | Ctrl on Win/Linux |
| N5 | Worktree toggle, base branch | UI | none |
| N6 | Environment: Local, SSH, Cloud, WSL | KEY (Cmd+Option+1-9) | WSL is Windows only; Alt+1-9 on Win/Linux |
| N7 | Saved environments list | APPDATA | none |

### Chat (C)

| ID | Item | Access | OS diff |
|---|---|---|---|
| C1 | Send prompt | KEY (paste + Enter) | paste is Cmd+V vs Ctrl+V |
| C2 | Stop / interrupt | KEY (Esc) | none |
| C3 | Queue a message while Claude works ("Queued", "Send queued message") - read queue | FILE | none |
| C4 | Queue a message - add | KEY (same as send while busy) | none |
| C5 | Attach files / images ("Add files or photos", drop) | UI | file dialog differs |
| C6 | Slash commands (`/`) | KEY (typed text) | none |
| C7 | @-mentions | KEY (typed text) | none |
| C8 | Plan mode | KEY (permission menu) | Ctrl on Win/Linux |
| C9 | Effort / thinking ("Effort" menu) | KEY (Cmd+Shift+E) | Ctrl on Win/Linux |
| C10 | Read output (streamed text lands in the transcript as it completes) | FILE | none |
| C11 | Copy message ("Copy message", "Copy as Markdown") | FILE -> clipboard | clipboard backend |
| C12 | Copy code block ("Copy code") | FILE -> clipboard | clipboard backend |
| C13 | Copy / export transcript ("Export session") | FILE | line endings |

### Side chat (SC)

| ID | Item | Access | OS diff |
|---|---|---|---|
| SC1 | Open ("New side chat", `/btw`) | KEY (Cmd+;) | Ctrl+; |
| SC2 | Ask | KEY (typed into focused side chat) | none |
| SC3 | Close ("Close side chat") | KEY (Cmd+\ closes focused pane) | Ctrl+\ |
| SC4 | Relation to main session: answers are not added to the main thread; side chats are separate session records linked by `spawnedFrom` | FILE | none |

### Tool approvals (A)

| ID | Item | Access | OS diff |
|---|---|---|---|
| A1 | See pending approval and tool-call details | FILE | none |
| A2 | Approve ("Allow once") | HUMAN | none |
| A3 | Always allow ("Allow for this session", "Always allow") | HUMAN | none |
| A4 | Deny | UI | none |
| A5 | Past decisions (`permissionDecision` on each tool result) | FILE | none |

### Code changes (D)

| ID | Item | Access | OS diff |
|---|---|---|---|
| D1 | Diff view ("Changes"; scope all / uncommitted / commit) | GIT | none |
| D2 | Toggle diff pane | KEY (Cmd+Shift+D) | Ctrl+Shift+D |
| D3 | File tree ("Files" pane) | FILE (walk session folder) | path separators |
| D4 | Accept a proposed edit (Manual mode) | HUMAN | none |
| D5 | Revert / discard changes ("Discard changes?") | GIT | none |
| D6 | Open in editor ("Open in" VS Code, Cursor, Zed; "Show in Finder") | OS open | Finder / Explorer / file manager |
| D7 | Comment on diff lines, submit comments | UI (submit: Cmd+Enter) | Ctrl+Enter |

### Terminal (T)

| ID | Item | Access | OS diff |
|---|---|---|---|
| T1 | Commands the session ran and their output | FILE | none |
| T2 | Toggle terminal pane | KEY (Ctrl+`) | same everywhere |
| T3 | New terminal tab, clear, close ("New terminal", "Clear terminal") | UI | none |

### Browser / preview (B)

| ID | Item | Access | OS diff |
|---|---|---|---|
| B1 | Toggle Browser pane | KEY (Cmd+Shift+B) | Ctrl+Shift+B |
| B2 | Navigate to URL (address bar) | UI | none |
| B3 | Reload, back, forward | UI | none |
| B4 | Screenshot ("Capture screenshot") - read saved screenshots | FILE (`tool-results/*.jpg`) | none |
| B5 | Console output | LOG (`in-app-browser.log`) + FILE | log path |
| B6 | Network output | FILE (tool results) | none |
| B7 | Element selection | KEY (Cmd+Shift+S) | Ctrl+Shift+S |
| B8 | Pages the session opened | FILE | none |

### Git and PRs (G)

| ID | Item | Access | OS diff |
|---|---|---|---|
| G1 | Branch, status | GIT | none |
| G2 | Commit ("Commit changes") | GIT | none |
| G3 | Push ("Commit and push") | GIT (confirm) | none |
| G4 | Create PR ("Create PR", "Create draft PR") | GIT via `gh` (confirm) | `gh` must be installed |
| G5 | PR / CI status | GIT via `gh` | same |

### Tasks, connectors, notifications (K)

| ID | Item | Access | OS diff |
|---|---|---|---|
| K1 | Task list / todos under a message | FILE | none |
| K2 | Background tasks pane (subagents, background commands, workflows) | FILE | none |
| K3 | MCP / connector status | FILE + LOG | none |
| K4 | Notifications (session finished, needs input, needs approval) | FILE (derived) | delivery is OS-native |
| K5 | Scheduled tasks ("routines") | APPDATA | none |

### Shortcuts and menus (H)

| ID | Item | Access | OS diff |
|---|---|---|---|
| H1 | Shortcut list ("Show keyboard shortcuts", Cmd+/) | static table | Cmd vs Ctrl |
| H2 | Send any listed shortcut | KEY | modifier mapping |
| H3 | Menu bar | UI | macOS global bar vs in-window menus |

## 2B. Additional discoveries

Found in the second sweep (context menus, hover actions, hidden panels, states, layout).

| ID | Item | Access | OS diff |
|---|---|---|---|
| X1 | Retry a response ("Retry", "Retry with {model}", "Lower effort and retry") | UI | none |
| X2 | Edit a sent message ("Edit message", "Edit and retry") | UI | none |
| X3 | Rewind ("Rewind to here", "Rewind and send", "Redo rewind") - checkpoints readable | FILE read; UI to act | none |
| X4 | Fork ("Fork from here", "Fork session", "Forked from {title}") - lineage readable | FILE read; UI to act | none |
| X5 | Expand / collapse tool calls; view modes Normal, Thinking, Verbose | FILE (full detail); KEY Ctrl+O cycles | same everywhere |
| X6 | Thinking blocks | FILE | none |
| X7 | Plan pane ("No plan yet", "Copy plan") | FILE | none |
| X8 | Split view ("Open in split view", Option-click) and pop-out window ("Open in new window", "Pop out") | UI | Option vs Alt click |
| X9 | Close focused pane; leave split view | KEY (Cmd+\, Cmd+Ctrl+W) | Ctrl+\, Ctrl+Alt+W |
| X10 | Side panel / session rail / activity panel toggles | UI | none |
| X11 | Window state (bounds, maximized, full screen), pane layout | APPDATA | none |
| X12 | Usage and cost: context percent, tokens, cost per session | FILE (`cost-state`) | none |
| X13 | Compact session (`/compact`), context (`/context`) | KEY (typed slash command) | none |
| X14 | Session info / ID / link ("Copy session ID", "Copy session link", "Copy session info") | FILE | none |
| X15 | Mark unread / completed ("Click to mark as unread") | UI | none |
| X16 | Custom sidebar sections ("Create section", "Move to section") - read | APPDATA; UI to change | none |
| X17 | Worktrees ("In a worktree", "Delete worktree", "Clean up inactive worktrees") | GIT + APPDATA | none |
| X18 | Find in session / changes / terminal / file ("Find in window") | FILE (search transcript) | none |
| X19 | Jump between prompts ("Jump to next prompt") | FILE (prompt index) | none |
| X20 | Message feedback ("Good response", "Bad response") | UI | none |
| X21 | Code review card (`/code-review`; "Walk through in changes", "Fix this one", "Apply fixes") | KEY to start; UI for card | none |
| X22 | Dev servers menu and `.claude/launch.json` | FILE | none |
| X23 | Files pane editor ("Auto save", "Go to line", "New file", "Preview") | FILE read; UI to edit | none |
| X24 | Path context menu ("Attach as context", "Copy" absolute/relative path/filename, "Show in Finder") | FILE + OS open | Finder / Explorer |
| X25 | Remote Control switch, "Continue in cloud" | UI | none |
| X26 | iOS Simulator pane | UI | macOS only |
| X27 | Artifacts pane ("Artifacts from this session appear here.") | FILE (publish tool calls) | none |
| X28 | Memory and Instructions (Environment card) | FILE (`projects/<slug>/memory`, `CLAUDE.md`) | none |
| X29 | Session lineage: started-by / nested sessions | FILE | none |
| X30 | Empty, loading and error states ("No changes", "Background tasks appear here", "Claude's response was interrupted.", "Couldn't start a session. Try again.", "5-hour limit reached") | FILE (interrupt and API-error flags) | none |
| X31 | Drag and drop: files onto prompt ("Drop files to attach"), sessions to pin/reorder, pane tabs, pane edges | UI | none |
| X32 | Command palette / go to file ("Go to file or search") | UI | none |
| X33 | Prompt suggestions (Tab / Right arrow accepts) | KEY | none |
| X34 | Fast mode and output style per session | FILE read; UI to change | none |
| X35 | Add folder to session ("Add folder to session") | FILE read (`shellFolders`); UI to add | none |
| X36 | Launch / focus the app, version, running state | OS | per-OS backend |
| X37 | App logs | LOG | log path |
| X38 | PR auto-fix / merge when ready ("Auto-fix", "Merge when ready") | UI | none |
| X39 | Queued-message actions ("Discard queued message", "Reorder queued message") | FILE read; UI to act | none |

## Final re-check

After writing this file the live app state was read once more (window layout, session list,
sidebar sections, this session's metadata) and compared with the tables. Added as a result:
X29 (the session list reports `startedBy` / `nestedUnder`), X34 (`fastMode`, `outputStyle` in
session metadata) and the `claude://claude.ai/epitaxy/<id>` link form used by S10.

## Skipped (Settings only, or out of scope)

- Everything under Settings: theme, notification toggles, keyboard-shortcut rebinding, worktree location, branch prefix, auto-archive after PR merge, "Allow bypass permissions mode", computer-use enablement, Browser tools toggle, Remote Control default, privacy.
- Account, plan, billing, usage-credit purchase.
- Chat and Cowork tabs, Projects, Artifacts gallery, Customize / plugin marketplace pages.
- SSH connection management dialogs and cloud environment editing (open from the new-session screen but edit saved app configuration).
- Quick Entry, dictation, tray icon.
