# Claude Desktop CLI 1.5.0 end-to-end review

December 9, 2026 · Tag `v1.5.0` (`5f35fd7`) · macOS 26.4.1 · Python 3.12.13 · Claude Desktop 18.57950.1. One-round follow-up to [REVIEW-1.4.0.md](REVIEW-1.4.0.md) using the existing disposable session in `e2e-test-folder` and the editable virtual environment.

## Results

| Command | Expected | Actual | Pass/fail | Evidence |
| --- | --- | --- | --- | --- |
| Editable install with `[ui,test]` and `--version` | Installed package matches the selected tag | Install succeeded and CLI printed 1.5.0 | Pass | Both exited 0 |
| Installed-command pytest suite | Match the release baseline | 173 passed, 2 opt-in display tests skipped in 8.07 s | Pass | Exit 0, 175 collected. Real-data reads and release regression tests ran |
| `chat send` from the nested Browser input | Refuse before pasting into an editable field inside a frame | Returned `composer_not_focused` with `focused_role: AXTextField` and `in_browser_page: true`. The loopback `about:srcdoc` field stayed empty | Pass | Exit 1, `ok: false`. App showed the focused empty input and latest chat user UUID stayed unchanged |
| `chat slash context` and `chat compact` starting in the nested input | Refuse before either command pastes text | Both returned `composer_not_focused`. Neither the input nor the composer gained text | Pass | Both dry-runs showed the proposed sequence. Both live exits were 1 with `ok: false`. App showed the empty nested field and idle session |
| `chat slash context` with focus moved after the first Enter | Block the second Enter if focus changes after autocomplete | The first Enter produced a `context` token in the composer. Focus then moved to the nested input. On resumption the CLI stopped with `composer_not_focused` | Pass | Exit 1 and `ok: false`. The token stayed in the composer, the nested input remained empty, and no user message was added |
| `chat compact` with focus moved after the first Enter | Block the second Enter if focus changes after autocomplete | The first Enter produced a `compact` token. Moving focus to the nested input triggered the recheck and blocked submission | Pass | Exit 1 and `ok: false`. The draft token stayed visible, the latest user message was unchanged, and compaction did not start |
| `chat send` starting in Browser address, Terminal input, and Changes | Move to the composer and record the exact probe from each field | All three landed as new exact chat messages. The Terminal probe was only `# focus-probe`. Changes returned `CHANGES-150` | Pass | All exited 0 with `verified: true`. Focus and new content were checked against the app and transcript |
| Normal `chat slash context` | Submit and verify its own transcript record | The app showed the new `/context` invocation and context visualization. CLI returned `command_recorded: true`, `transcript_activity: true`, `verified: true` | Pass | Exit 0 and `ok: true`. `chat find` increased by one and `chat prompts` contained a new matching command record |
| Normal `chat compact` | Submit with both guards, and withhold verification until its record appears | Claude started and finished compaction. The CLI returned `command_recorded: false`, `transcript_activity: true`, `verified: null` within its 20-second window. A later `chat prompts` showed the new Compact record | Pass for live submission and delayed verification | Exit 0 and `ok: true`. Observed both “Compacting session” and “Compacted session” in Claude |
| `chat queue-add` during compaction | Preserve correct unknown-delivery behavior | The app showed the exact message queued. CLI returned `delivered: unknown`, `verified: null`. After compaction the original message ran and Claude replied `QUEUE-150` | Pass | Exit 0. Live queue and reply matched the later transcript without any retry |
| Isolated verification replay of assistant and inline user quotes, plus truncated JSON | Reject quoted markers and incomplete records | All three were rejected | Pass in fixture | Exercised the release parser directly. The suite also ran the quoted-marker regression |
| Isolated replay of ordinary user text starting with a literal marker | Avoid claiming a command was recorded from ordinary text | The CLI treated the synthetic text-only record as the command and returned `command_recorded: true`, `verified: true` | Fail in fixture | Exit 0. The isolated Click invocation supplied no app command record, just the literal prefix |
| Isolated focus-role telemetry replay | Report the role checked before paste | Result reported the role from the second Enter check instead | Fail in fixture | Pre-paste role was `AXTextArea`; reported value was the simulated final `AXComboBox` |
| Scoped status, approvals, last tool, and terminal output after the approval probe | Surface a real request and record the user's decision | `needs_input` and one pending Bash call marked `awaiting_approval`. After the user chose Allow once, pending cleared and the marker appeared in output | Pass | CLI recorded `accept`, `user_temporary`, `grantScope: once`. Result matched the app |
| All 27 tagged UI commands in dry-run | Preview all routes without dispatch | All 27 returned `executed: false` | Pass for preview | Exit 0 and `ok: true` for each |

The two interrupted slash tests used the installed CLI entry point with a test-only pause in its existing wait after the first Enter. Only that delay changed. Focus was moved through the real app, and the guard and second-Enter logic ran as installed. No source file or installed script was modified. The unsubmitted test drafts were cleared before the normal runs.

## Findings

### P2 · A literal user-text prefix can still falsely verify a slash command

The new parser rejects assistant quotes and markers in the middle of a user message. It still treats any complete user text beginning with the marker as the app's command record. An isolated replay fed the CLI an ordinary user record beginning with the literal marker, without an actual invocation. It returned `command_recorded: true` and `verified: true`. Require the app's command-record structure where available, and avoid claiming verification when plain prompt text is indistinguishable from it. [Command-record parser](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L812)

### P3 · Reported pre-paste focus is the final focus sample

`focused_role_before_paste` is populated from the last focus check. With separate checks before paste and before both Enter presses, it can describe a different control than the paste target. The isolated replay observed three distinct allowed roles and reported the final one. Record the pre-paste sample separately or expose the checks in order. [Focus telemetry](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L89) · [Send sequence](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L779)

## What changed since the last review

| Previous finding | v1.5.0 result |
| --- | --- |
| Nested Browser input received the prompt | Blocked before any paste in the real nested frame |
| Slash verification accepted an assistant's quoted marker | Fixed in replay and release tests. Genuine Context verified live. Ordinary user text starting with the marker still falsely verifies in a fixture |
| Second Enter lacked a composer check | Blocked live for both Context and Compact after an actual mid-sequence focus change. Both commands also submitted successfully in normal runs |

## Scope

macOS only. The live checks focused on the changes from v1.4.0 and the prescribed focus and approval regressions. Unchanged shortcuts exercised in earlier rounds were previewed here and are not counted as fresh live passes. A side-chat prompt or a full two-session split would exceed the one-session scope. The fixture server and tab were closed, the disposable session was retained, and its Git working tree stayed clean. No app settings, CLI source, or Git history were changed by the reviewer.

## Resolution (v1.5.1)

| Finding | Verified against the code | Action in v1.5.1 |
| --- | --- | --- |
| P2 · A literal user-text prefix falsely verifies a slash command | Confirmed in a fixture. The app records a real slash command as a user message in exactly this form, so the files cannot tell them apart | Not fixed. Documented as a known limit: it needs a typed prompt that starts with the literal marker during the check |
| P3 · Reported pre-paste focus is the final sample | Confirmed | Fixed: `focused_role_before_paste` is the first sample; `focused_roles` lists all in order |

