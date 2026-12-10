# CLAUDE_DESKTOP.md - harness analysis and SOP

Software: Claude Desktop, Code mode. Analysis input: `../../EXPLORATION.md`.
Methodology: `CLI-Anything/cli-anything-plugin/HARNESS.md`, followed by hand (no `/plugin`, no slash commands, no `claude` CLI).

## Phase 1 - Analysis

| HARNESS question | Answer for Claude Desktop Code mode |
|---|---|
| Backend engine | An Electron shell that runs one Claude Code process per session. The session process writes its conversation to `~/.claude/projects/<slug>/<id>.jsonl`; the shell writes one JSON record per session under `<data>/claude-code-sessions/`. |
| Data model | JSON session records, JSONL transcripts, JSON preference files, plain-text logs. All readable without the app. |
| Existing CLI tools | `git` and `gh`, which the app itself calls for the Changes pane and PRs. The `claude` CLI is deliberately not used. |
| GUI action -> API mapping | Reads map to files. Writes have no public API: only deep links (`claude://claude.ai/epitaxy/<id>`), keyboard shortcuts, or pointer input. |
| Command / undo system | None exposed. The CLI's own undo covers only its "current session" pointer. |

## Phase 2 - Design

- Interaction model: subcommand CLI and REPL (REPL is the default with no arguments).
- One command group per area of EXPLORATION.md, 16 groups, 146 commands.
- State: `~/.cli-anything/claude-desktop/state.json` (current session, undo / redo), saved with file locking. Never inside the app's data.
- Output: human tables by default; `--json` everywhere with one envelope.
- Route order: files -> app state -> logs -> git / gh -> deep link -> keyboard automation -> clear failure.
- All OS differences sit in `cli_anything/claude_desktop/plat/` (`base.py` plus `macos.py`, `windows.py`, `linux.py`).

## How HARNESS.md rules map to this app

HARNESS.md was written for apps that render files (GIMP, Blender, LibreOffice). Claude Desktop renders nothing, so three rules are applied by analogy:

| Rule | Applied as |
|---|---|
| "The real software is a hard dependency; no reimplementation" | The CLI never fabricates session data and never reimplements the agent. It reads what the real app wrote and drives the real app for actions. `real_app` tests fail, not skip, when the app is missing. Read commands are allowed to run on a copied data folder so the data layer can be tested on machines without the app, as the brief requires. |
| `core/project.py`, `core/session.py`, `core/export.py` | `project.py` = project folders; `session.py` = CLI state with undo / redo and `_locked_save_json`; `export.py` = transcript export with `EXPORT_PRESETS`, verified by reading the output back. |
| Preview commands | Not applicable: there is no rendered intermediate state. Screen-scraping the window is forbidden by HARNESS.md, so no `preview` group exists. |

## Rendering gap assessment

There is no rendering step, so there is no rendering gap in the HARNESS.md sense. The equivalent risk here is a **view gap**: the app shows things that are not on disk. Known cases: the `unread` mark, the exact moment a request card is on screen (inferred), streamed text before a block is finished, and the contents of pop-up menus. Each is listed under Limitations.

## Validation against HARNESS.md

| Check group | Result | Notes |
|---|---|---|
| Directory structure | pass | `cli_anything/` has no `__init__.py`; `core/`, `utils/`, `tests/`, plus `plat/` for the OS layer |
| Required files | pass | README, `claude_desktop_cli.py`, `core/project.py`, `core/session.py`, `core/export.py`, TEST.md, both test files, this file |
| CLI standards | pass | Click, command groups, `--json`, `--project`, `handle_error`, REPL default, global state |
| Core modules | pass with deviation | `project.py` has `open_project`, `info`, `list_profiles`; no `create` / `save`, because the CLI never writes the app's data. `session.py` has `Session` with undo / redo / snapshot. `export.py` has `render`, `export`, `EXPORT_PRESETS`. |
| Test standards | pass with deviation | Plan and results in TEST.md; `TestCLISubprocess` uses `_resolve_cli`, no `cwd`; 122 pass. Deviation: `real_display` tests are opt-in instead of always-on. |
| Documentation | pass | README (install, usage, command reference, examples), this file, no copy of HARNESS.md |
| Packaging | pass | `find_namespace_packages(include=["cli_anything.*"])`, entry point `cli_anything.claude_desktop.claude_desktop_cli:main`, Python >= 3.10 |
| Code quality | pass | No bare `except:`; OS paths only inside `plat/` |
| Preview rules | not applicable | No rendered intermediate state; screen-scraping is forbidden by HARNESS.md |

Naming deviation: the package is `claude_desktop` (underscore) and the command is `cli-anything-claude-desktop` (hyphen), because a Python package name cannot contain a hyphen.

## Coverage table

Status: **A** automated over a stable route and verified on macOS against the real app's data. **U** UI automation: implemented, tested with dry-run and a fake backend, **not run against the live window** (see Limitations). **N** not automatable: the command exists and fails with a clear error. **H** human only by design. `+` marks additional discoveries (section 2B).

| ID | Action found | Command | Route | Status |
|---|---|---|---|---|
| S1 | Browse sessions | `sessions list` | FILE | A |
| S2 | Search sessions | `sessions list -q`, `sessions search` | FILE | A |
| S3 | Filter | `sessions list --status/--project/--archived/--pinned` | FILE | A |
| S4 | Sort and group | `sessions list --sort/--asc/--group-by`, `sessions sections` | FILE | A |
| S5 | Read pins | `sessions list --pinned` | APPDATA | A |
| S6 | Pin / unpin | `sessions pin`, `sessions unpin` | - | N |
| S7 | Archive / unarchive | `sessions archive`, `sessions unarchive` | - | N |
| S8 | Rename | `sessions rename` | - | N |
| S9 | Delete | `sessions delete` | - | N |
| S10 | Switch session | `sessions switch` | LINK | U |
| S11 | Next / previous | `sessions next`, `sessions previous` | KEY | U |
| S12 | Status | `sessions status`, `sessions list --status` | FILE | A (no `unread`) |
| S13 | Folder grouping, sections | `sessions projects`, `sessions sections` | FILE | A |
| S14 | Close session | `sessions close` | KEY | U |
| N1 | New session | `sessions new` | KEY | U |
| N2 | Choose folder, project or saved environment | `sessions new --folder / --project / --preset`, `sessions workspaces` | LINK | U |
| N3 | Model | `sessions new --model-item`, `chat model` | KEY | U |
| N4 | Permission mode | `chat permission-mode` (opens menu; choice is yours) | KEY | U / H |
| N5 | Worktree, branch | `sessions new --worktree/--branch` | - | N |
| N6 | Environment | `sessions new --environment N` | KEY | U |
| N7 | Saved environments | `sessions presets` | APPDATA | A |
| C1 | Send prompt | `chat send` | KEY | U |
| C2 | Stop | `chat stop` | KEY | U |
| C3 | Read queue | `chat queue` | FILE | A |
| C4 | Queue a message | `chat queue-add` | KEY | U |
| C5 | Attach files | `chat attach` | - | N |
| C6 | Slash commands | `chat slash` | KEY | U |
| C7 | @-mentions | `chat mention` | KEY | U |
| C8 | Plan mode | `chat plan-mode` | KEY | U |
| C9 | Effort | `chat effort` | KEY | U |
| C10 | Read output | `chat read`, `chat turns`, `chat show`, `chat wait` | FILE | A |
| C11 | Copy message | `chat copy-message` | FILE | A |
| C12 | Copy code block | `chat copy-code` | FILE | A (fixture data only; see results) |
| C13 | Copy / export transcript | `chat copy-transcript`, `chat export`, `sessions export` | FILE | A |
| SC1 | Open side chat | `side-chat open` | KEY | U |
| SC2 | Ask | `side-chat ask` | KEY | U |
| SC3 | Close | `side-chat close` | KEY | U |
| SC4 | Relation to main session | `side-chat list` | FILE | A |
| A1 | Pending approval, details | `approvals list`, `approvals show` | FILE | A (fixture data; no live request was pending) |
| A2 | Approve | `approvals approve` | - | H |
| A3 | Always allow | `approvals always-allow` | - | H |
| A4 | Deny | `approvals deny` | - | N |
| A5 | Past decisions | `approvals history` | FILE | A |
| D1 | Diff view | `changes files`, `changes diff` | GIT | A |
| D2 | Toggle diff pane | `changes pane` | KEY | U |
| D3 | File tree | `files tree` | FILE | A |
| D4 | Accept edit | `changes accept` | - | H |
| D5 | Revert | `changes discard --yes` | GIT | A |
| D6 | Open in editor | `files open`, `files reveal` | OS | A (code path; no editor was launched in tests) |
| D7 | Comment on diff | `changes comment` | - | N |
| T1 | Commands and output | `terminal commands`, `terminal output` | FILE | A |
| T2 | Toggle terminal | `terminal pane` | KEY | U |
| T3 | New tab, clear | `terminal new-tab`, `terminal clear` | - | N |
| B1 | Toggle Browser pane | `browser pane` | KEY | U |
| B2 | Navigate | `browser navigate` | - | N |
| B3 | Reload | `browser reload` | - | N |
| B4 | Screenshots | `browser screenshots` (read), `browser screenshot` (take) | FILE / - | A / N |
| B5 | Console | `browser console` | LOG | A |
| B6 | Network | `browser network` | FILE | A |
| B7 | Select element | `browser select-element` | KEY | U |
| B8 | Pages opened | `browser history` | FILE | A |
| G1 | Branch, status | `git status`, `git branches`, `git log` | GIT | A |
| G2 | Commit | `git commit` | GIT | A |
| G3 | Push | `git push --yes` | GIT | implemented, not run (needs your go-ahead) |
| G4 | Create PR | `git pr-create --yes` | GIT | implemented, not run (`gh` not installed here) |
| G5 | PR status | `git pr-status` | GIT | implemented, not run (`gh` not installed here) |
| K1 | Task list | `tasks todos` | FILE | A |
| K2 | Background tasks | `tasks background`, `tasks subagents`, `tasks stop` | FILE / - | A / N |
| K3 | Connector status | `connectors list`, `connectors log` | FILE | A |
| K4 | Notifications | `notifications list` | FILE | A |
| K5 | Scheduled tasks | `tasks scheduled` | APPDATA | A |
| H1 | Shortcut list | `shortcuts list` | static | A |
| H2 | Send a shortcut | `shortcuts press`, `shortcuts show` | KEY | U |
| H3 | Menu bar | `shortcuts menu` | - | N |
| X1+ | Retry | `chat retry` | - | N |
| X2+ | Edit message | `chat edit` | - | N |
| X3+ | Rewind | `chat checkpoints` (read), `chat rewind` | FILE / - | A / N |
| X4+ | Fork | `sessions lineage` (read), `sessions fork`, `chat fork-from` | FILE / - | A / N |
| X5+ | Expand tool calls, view modes | `chat tool`, `chat read --view`, `chat view-mode` | FILE / KEY | A / U |
| X6+ | Thinking | `chat thinking` | FILE | A |
| X7+ | Plan pane | `tasks plan` | FILE | A |
| X8+ | Split view, pop-out | `window split`, `window pop-out` | - | N |
| X9+ | Close pane, leave split | `window close-pane`, `window leave-split` | KEY | U |
| X10+ | Side panel toggles | `window side-panel` | - | N |
| X11+ | Window state | `window state` | APPDATA | A |
| X12+ | Usage and cost | `sessions usage` | FILE | A |
| X13+ | Compact, context | `chat compact`, `chat slash context` | KEY | U |
| X14+ | Session id / link / info | `sessions link`, `sessions copy` | FILE | A |
| X15+ | Mark unread | `sessions mark-unread` | - | N |
| X16+ | Sidebar sections | `sessions sections` (read), `sessions move` | APPDATA / - | A / N |
| X17+ | Worktrees | `git worktrees` | GIT | A |
| X18+ | Find in session | `chat find` | FILE | A |
| X19+ | Jump between prompts | `chat prompts` | FILE | A |
| X20+ | Feedback | `chat feedback` | - | N |
| X21+ | Code review | `chat slash code-review` | KEY | U |
| X22+ | Dev servers | `browser dev-servers` | FILE | A |
| X23+ | Files pane editor | `files read` (read), `files edit` | FILE / - | A / N |
| X24+ | Path context menu | `files copy-path`, `files reveal` | FILE / OS | A |
| X25+ | Remote Control | `sessions remote-control` | - | N |
| X26+ | iOS Simulator pane | `window simulator` | - | N |
| X27+ | Artifacts pane | `sessions artifacts` | FILE | A |
| X28+ | Memory, instructions | `project memory`, `project instructions`, `project info` | FILE | A |
| X29+ | Session lineage | `sessions lineage` | FILE | A |
| X30+ | Empty / error states | every read command returns empty lists or a coded error | FILE | A |
| X31+ | Drag and drop | `chat attach`, `sessions move`, `window resize-pane` | - | N |
| X32+ | Command palette | `shortcuts palette` | - | N |
| X33+ | Prompt suggestions | `chat accept-suggestion` | KEY | U |
| X34+ | Fast mode, output style | `sessions show` (read) | FILE | A (read only) |
| X35+ | Add folder to session | `sessions show` (`extra_folders`) | FILE | A (read only) |
| X36+ | Launch / focus / version | `app launch`, `app focus`, `app info`, `app doctor` | OS | A (`info`, `doctor`); U (`launch`, `focus`) |
| X37+ | Logs | `app logs` | LOG | A |
| X38+ | PR auto-fix, auto-merge | `git pr-auto-fix` | - | N |
| X39+ | Queued-message actions | `chat queue` (read), `chat queue-remove` | FILE / - | A / N |

Totals: 113 items found (74 from the checklist, 39 additional discoveries). automated over a stable route: 49; UI automation (not live-verified): 25; not automatable: 24; read automated, action not automatable: 7; human only: 3; implemented, not run: 3; UI automation opens it, choice is human: 1; read automated, action by UI automation: 1.

## Limitations

1. **UI automation is only partly proven live (macOS only).** Two independent reviews ran commands against the real app (`REVIEW.md`, `REVIEW-1.1.0.md`). Verified live in v1.1.0: `sessions switch`, `sessions new`, `chat send` with verification, `app focus`, `shortcuts show`, `changes pane`, `terminal pane`, `browser pane`. Everything else tagged `[UI automation]` is dry-run only. **Keyboard focus cannot be verified from files**: opening a session by deep link leaves focus where it was (the review saw it stay in the Browser address field). v1.2.0 presses the app's `focusMessageBox` shortcut (`cmd+shift+h`, taken from the installed app's key table, version 18.57950.1) before typing; this step has not been run live and may be behind a feature flag. `chat send` verifies the transcript afterwards.
2. **Not automatable (35 commands)**: actions behind hover menus, native file dialogs, drags and modifier-clicks. They fail with exit code 3 and say where to click.
3. **Human only (3 commands, plus picking a permission mode)**: by design.
4. **`unread` status** is not on disk. `needs_input` is inferred (busy process + unanswered tool call for 8+ seconds in a manual permission mode) and can lag.
5. **Windows and Linux paths are from documentation, not from a machine.** The first existing candidate is used; `CLAUDE_DESKTOP_DATA_DIR` overrides.
6. **Linux**: Claude Desktop is a beta there. UI automation needs X11.
7. **Cloud and SSH sessions** live elsewhere and are not listed.
8. **Streaming**: text appears once the app writes a finished block to the transcript, not token by token.
9. **`chat model` / `chat effort --item N`** pick by position; the menu order is not known to the CLI.
10. The on-disk formats are internal to the app and can change with any update.
