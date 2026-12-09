# Claude Desktop CLI 1.1.0 end-to-end rerun

December 9, 2026 · Commit `f48dc8b` · macOS 26.4.1 · Python 3.12.13 · Claude Desktop 18.57950.1. This is a follow-up to [the 1.0.0 review](REVIEW.md). `cli` means `.venv/bin/cli-anything-claude-desktop`. Live actions use the single disposable session from the first review, scoped to `e2e-test-folder`.

## Results

| Command | Expected | Actual | Pass/fail | Evidence |
| --- | --- | --- | --- | --- |
| Editable install with `[ui,test]` and `pip check` | Use 1.1.0 in the existing virtual environment | The editable source already had the fixes, while installed metadata still said 1.0.0. Reinstall registered 1.1.0 successfully | Pass | `pip check` found no broken requirements |
| `cli --json app doctor` | Report dependency and Accessibility checks separately | App, data, transcripts, Git, PyAutoGUI, Accessibility, and clipboard available. `gh` absent | Pass | Exit 0, `ok: true`, `ui_permission.granted: true`, `ui_automation.detail: ready` |
| Installed-command pytest suite | Match the 1.1.0 baseline | 139 passed, 2 skipped, 141 collected in 6.90 s | Pass | Exit 0. The standard run excluded the two opt-in display tests. It exercised real-app read tests, plus fixture and regression tests |
| Installed-command pytest after packaging refresh, display opt-in enabled, `-k 'not test_show_shortcuts_panel'` | Rerun with the live focus test | 140 passed, 1 deselected in 6.41 s | Pass | Exit 0. The shortcuts-panel command had already been checked in the live app, where it opened a Settings page. It was excluded from the automated rerun to avoid reopening that page |
| 62 real-data CLI invocations | Correct JSON envelopes, exit codes, and sampled data | All 62 matched. Of these, 59 succeeded and three returned the expected errors | Pass | Covers app, sessions, chat, side chat, approvals, changes, files, terminal, browser, Git, tasks, connectors, notifications, shortcuts, window, and project |
| `chat read` pagination and reverse, `chat export` | Preserve ordering and produce valid exports | Two pages reassembled to four original messages. Reverse matched the inverse. Markdown, JSON and ZIP validated | Pass | Parsed payload equality, Markdown marker, JSON messages and ZIP CRC check |
| Unknown session, missing argument, existing export | Coded errors with documented exits | `session_not_found` (1), `usage_error` (2), `file_exists` (1) | Pass | `ok: false` for each expected error |
| 35 unavailable command routes and 3 human-only stubs | Return clear refusals with hints | All 35 returned `not_automatable` (3); all three fixture stubs returned `human_decision_required` (4) | Pass | Each returned `ok: false` with a hint. No approval command was invoked on real data |
| All 27 tagged UI commands in dry-run, plus `sessions new --folder` | Preview UI routes and refuse unsupported folder selection | All 27 previews succeeded and reported `executed: false`. Folder selection returned exit 3, `not_automatable` | Pass | Installed CLI output. Only the subset listed as live was executed |
| `sessions switch -s <temp>` | Activate the exact existing temp session | Claude switched from another view to the disposable session | Pass | Dry-run previewed its deep link. Exit 0. Accessibility URL and CLI working directory matched |
| `chat send -s <temp> <Unicode prompt> --wait 45` | Deliver exact Unicode, wait for `RERUN-PONG` and a code block | Exact `café ✓ 日本語 🚀` prompt at index 5 and matching reply/code | Pass | Dry-run first. Exit 0, `verified: true`, `delivered: recorded`. Transcript and Claude view agreed |
| `sessions new` | Cmd+N opens a blank draft without creating another persisted session | Claude showed a blank New session screen | Pass | Dry-run first, live exit 0. No prompt was submitted there. Returned using the temp session deep link |
| `app focus`, `shortcuts show`, `shortcuts press stop` | Activate Claude, open keyboard shortcuts, leave the shortcuts view | Cmd+/ opened the shortcuts page, which this Claude version renders under Settings. Sent Escape and used the temp deep link to return to the session | Pass for focus and opening | Dry-run first, all exited 0. Escape was dispatched and its independent effect was unverified. No setting was changed |
| `changes pane`, `terminal pane`, `browser pane` | Open the named panes on the temp session | All three opened. Changes showed no changes and matched the empty Git diff. Terminal focused the shell input. Browser focused its address field | Pass | Dry-run before each command. Accessibility tree showed each pane on the target session |
| `sessions switch -s <temp>` while its Browser address field was focused | Observe whether reopening the target also focuses its prompt | Same address field stayed focused | Fail for prompt-focus assumption | Deep link returned 0. Accessibility confirmed focus before and after. It was moved to the verified prompt box before the next send |
| `chat send --wait 0.01` and scoped `chat wait` | A delivered prompt with no timely reply exits 5, then can be read later | Coded timeout had `delivered: true` and prompt index 7. Readback matched the exact prompt. Later wait succeeded | Pass | Exit 5 and `ok: false`, then exit 0 and `ok: true`. Timeout text rounded 0.01 s to 0 s |
| `chat send --wait 10 --no-verify` | Reject incompatible flags before submitting anything | Returned usage error after submitting the text. Claude answered it | Fail | Dry-run accepted the combination. Live exit 2, `ok: false`, `usage_error`. The exact probe appeared as the latest user message |
| Scoped `sessions status`, `approvals list --min-wait 0`, `approvals history`, `approvals show 1`, and `chat tool 1` | Detect a genuine request and observe its resolution after the user decides | `needs_input`, then one Bash request marked `awaiting_approval` with process status `waiting`. After the user acted, pending cleared and the tool returned `CLI_APPROVAL_PROBE` | Pass, with a decision-label discrepancy | The user reported “Allowed once.” The stored decision was `accept` with source `user_permanent`. This run verified the record and output, without verifying what policy Claude saved |
| `terminal commands`, `terminal output -1`, then `terminal output -s <temp> -- -1` | Read the recorded Bash command and its output | Listed one command. A bare `-1` failed as an option. Adding `--` returned the marker | Fail for bare `-1` | Exits 0, 2, and 0. Error was `usage_error` with “No such option '-1'” |
| `chat copy-message`, `chat copy-code`, `chat copy-transcript` | Copy the requested real content | Clipboard matched the last reply, contained the `print(1)` block and contained both transcript markers when requested | Pass | Exit 0 for each. Read back with `pbpaste` and restored the previous clipboard text |
| `browser console`, `browser network`, `connectors log`, `sessions search` | Read logs, recorded network activity, and search output | All four returned expected success. The scoped network list was empty | Pass | Exit 0, valid JSON. No browser navigation performed |
| `sessions current`, `use`, `undo`, `redo` | Update and restore the CLI selection | All succeeded in a separate CLI state directory | Pass | Exit 0, valid JSON. This check isolated the user's CLI defaults |
| `git pr-status -s <temp>` | Return a clear dependency error without `gh` | `gh_not_found` | Pass for the error path | Exit 1 and `ok: false`. PR behavior was unavailable |
| Isolated replay of an overlapping turn and an unrelated queue entry | Return only the reply that belongs to the requested prompt and verify only exact new queue entries | First send returned the second turn's reply. A send of `go` was marked verified against an existing `please go now` queue entry | Fail | In-process Click commands returned exit 0 with `verified: true`. Fixture-only, with no UI input |
| Isolated replay of a stale call with an idle process | Distinguish an abandoned call from a live approval | Reported `awaiting_approval` alongside process status `idle` | Fail | Exit 0. Used a synthetic stale transcript and the real parser and inference logic |
| Injected macOS `FailSafeException` | Return a structured error from the new Quartz route | Returned `ui_failsafe` | Pass in fixture | Exit 1, `ok: false`, JSON decoded. No key was posted |

## Findings

### P1 · Invalid send options still submit the prompt

`chat send --wait 10 --no-verify` performs the UI send before rejecting the flag combination. The live test returned a usage error, but its exact text and Claude's reply both appeared in the temporary transcript. An automation caller can interpret the error as no submission and retry. Validate the combination before dispatch and reject it in dry-run too. [Send option validation](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L819)

### P1 · Foreground-app checking leaves the focused input unverified

Reopening the same session by its deep link left focus in the Browser address field. Opening Terminal also moved focus to its shell input. The send path checks the foreground application, then pastes and presses Enter before it verifies the transcript. A prompt could go to a different field, including a shell input. The run confirmed retained Browser focus using the same link as the send path and moved focus to the composer before transmitting any test text. Validate the active session and composer before both paste and Enter. [Open session steps](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L26) · [Foreground check](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L94) · [Paste and enter sequence](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L766)

### P2 · Delivery verification still accepts another turn or queue entry

After finding the correct prompt, the wait accepts the last assistant message as long as its index is greater. A fixture with two complete turns returned the second reply for the first prompt. Queue verification checks for a substring anywhere in a serialized waiting record and does not anchor it to the send. A separate fixture reported that `go` was delivered when the only waiting text was the pre-existing `please go now`. Match replies to the verified turn and require an exact, newly observed queue entry. [Reply selection](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L850) · [Queue matching](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L779)

### P2 · An idle process can still produce a stale approval alert

The previous archived-session case passes. The new classification treats any process record as live and evaluates the stale-tool heuristic even when that process says `idle`. The fixture returned `awaiting_approval` for a stale call while `process_status` was `idle`. Use the same process-state interpretation as `sessions status`, and distinguish unresolved calls on idle sessions from approval requests. [Approval inference](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L980) · [Session status](claude-desktop/agent-harness/cli_anything/claude_desktop/core/store.py#L123)

### P3 · Negative terminal indices need an option separator

The help describes `-1` as the last command, but supplying it as a bare argument returned “No such option '-1'.” Omitting the index uses the same default. For explicit negative indices the working form is `terminal output -s <temp> -- -1`. Document the separator or parse negative indices as positional arguments. [Terminal output command](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L1169)

## What changed since the first review

| 1.0.0 finding | 1.1.0 verification |
| --- | --- |
| Cmd+N did nothing and Cmd+V submitted `v` | Both chords worked live. Prompt focus remains a separate issue when another pane owns focus |
| Doctor treated library importability as readiness | Separate permission and readiness checks observed live. Permission denial covered by the suite |
| Send accepted wrong text and returned success on timeout | Exact Unicode delivery and exit 5 verified live. Wrong-text detection passed in the suite. Reply and queue correlation still have the fixture failures above |
| Stale archived call appeared pending | Archived regression passed and a genuine live request was detected. Idle-process stale calls remain misclassified |
| PyAutoGUI fail-safe escaped the JSON envelope | Verified on the macOS backend with an injected fail-safe. A physical corner stop was not repeated |

## Scope and local state

Only macOS was exercised. The preview sweep covered every tagged UI command. The results table identifies the live subset. Live next/previous and side-chat actions were left out to keep the run within the one temporary session. Repository mutations, account or application setting changes, publishing, and destructive actions were outside scope. The test repository remained clean, the temporary session was retained for inspection, and this report is the only project file added.

## Resolution (added by the maintainers for v1.2.0)

All five findings were confirmed in the source; see [CHANGELOG.md](CHANGELOG.md).

| Finding | Status in v1.2.0 |
| --- | --- |
| P1 · Invalid send options still submit the prompt | Fixed; rejected before dispatch and in dry-run |
| P1 · Focused input unverified | Mitigated, not solved. The app's "Focus the message box" shortcut (`cmd+shift+h`) is pressed before typing. **Not re-run live.** Focus still cannot be verified from files; `chat send` detects a misdelivery only afterwards |
| P2 · Verification accepts another turn or queue entry | Fixed; reply comes from the prompt's own turn, queue match must be exact and new |
| P2 · Idle process produces a stale approval alert | Fixed; reported as `unresolved_session_idle` |
| P3 · Negative indices need a separator | Fixed for all index commands |

Also noted from this report: `shortcuts show` opens a page under Settings, and the stored decision source was `user_permanent` for a request allowed once. Both are documented as limits.
