# Claude Desktop CLI 1.3.0 end-to-end review

December 9, 2026 · Tag `v1.3.0` (`90c279b`) · macOS 26.4.1 · Python 3.12.13 · Claude Desktop 18.57950.1. Second round of the review loop. Follow-up to [REVIEW-1.2.0.md](REVIEW-1.2.0.md).

## Results

| Command | Expected | Actual | Pass/fail | Evidence |
| --- | --- | --- | --- | --- |
| Editable install with `[ui,test]`, then `cli --version` | Match the tag | Installed and printed 1.3.0 | Pass | Both exited 0 |
| Installed-command pytest suite | Match release baseline | 157 passed, 2 opt-in display tests skipped in 9.43 s | Pass | Exit 0. Real read tests and new fixtures ran |
| `chat send` from Browser address and Terminal input | Switch to the composer before pasting and record the exact probes | Both delivered a new exact user message. The Terminal probe used only `# focus-probe` | Pass | Exit 0, `verified: true`, `focused_role_before_paste: AXTextArea`, app and transcript matched |
| `chat send` from Changes with the pointer at the fail-safe corner | Abort cleanly with no delivery | Structured `ui_failsafe` error, unchanged latest user message | Pass for fail-safe | Exit 1, `ok: false`. The successful Changes focus path still needed a retry |
| `chat send --wait` from Changes after moving the pointer | Switch to the composer and record the unchanged probe | Exact new prompt and `CHANGES-130` reply | Pass | Exit 0, `verified: true`, role `AXTextArea`. App and transcript matched |
| `chat send` from a non-editable embedded Browser page | Stop before pasting if the page retains focus | `composer_not_focused` with role `AXWebArea` | Pass | Exit 1, `ok: false`. The empty composer, focused page and unchanged latest user message were observed |
| `chat send` from an editable field in a local Browser page | Reject focus outside the Claude composer before pasting | Test text appeared in the web page's input. CLI returned `prompt_not_delivered` only afterward | Fail | Exit 1, `ok: false`. Accessibility showed the exact marker inside the loopback-only fixture. No new chat message appeared |
| `chat slash context` and `chat compact` | Get past autocomplete and submit | `/context` appeared as a submitted command with a context visualization. `/compact` appeared as a submitted command followed by “Compacting session” | Pass for submission | Both exited 0 and reported `verified: true` with transcript activity. `chat find` found both commands. App composer was empty after submission |
| `chat queue-add` while Compact was working | Queue with Cmd+Enter and confirm delivery | The app showed one queued message with the exact probe. CLI returned `queue_not_confirmed`; `chat queue` had no matching waiting or history record at that point. On completion the original queued prompt ran and Claude answered it | Fail for confirmation | Exit 1, `ok: false`. Later app and exact transcript readback proved delivery without a retry |
| `chat mention notes.txt` | Submit a recognized file mention with the new focus guard | App rendered the file mention and Claude replied with the requested marker | Pass | Exit 0, role `AXTextArea`, exact user message prefix in transcript |
| Approval probe and scoped status, approvals and output reads | Surface a real request, then record the user's decision | `needs_input` and one `awaiting_approval` Bash call. After the user chose Allow once, the pending list cleared and the Ruby marker appeared | Pass | CLI recorded `accept`, `user_temporary`, `grantScope: once`. Output matched the app |
| 27 tagged UI dry-runs | Preview every tagged route without dispatch | All 27 returned previews with `executed: false` | Pass for preview | Exit 0, `ok: true` for each |
| Unreplied-turn release fixture | Return an error when a later prompt closed the requested turn without a reply | The regression case now returned `no_reply` | Pass in fixture | Suite exercised exit 1, `ok: false`, and `delivered: true`. No live rapid-overlap turn was staged |
| Slash verification activity fixture | Distinguish unrelated transcript writes from the submitted command | A size-only change reported `verified: true` | Fail | The fixture injected unrelated growth and no command record, with exit 0 |
| `browser toggle` from the new error hint | Find the suggested recovery command | Unknown command | Fail | Exit 2, `usage_error`. The available command is `browser pane` |

## Findings

### P1 · The focus guard lets a Browser text field receive the prompt

The release stops before pasting into an `AXWebArea`. It still pasted the caller's text into an ordinary input inside that same embedded web view. The loopback fixture displayed the exact probe after the send attempt, and the intended transcript was unchanged. The guard filters a small role list and cannot tell an unrelated editable control from the composer. Identify the focused composer rather than checking only its role, and validate again before Enter. [macOS focus probe](claude-desktop/agent-harness/cli_anything/claude_desktop/plat/macos.py#L91) · [Role check](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L117)

### P2 · Queue verification can fail while the app visibly holds the message

Cmd+Enter queued the message during a real compaction. The app listed the exact probe, but the CLI returned `queue_not_confirmed` and the transcript-based queue reader showed no matching event. After compaction, the original queued message ran without a retry. Treat unobservable delivery as indeterminate and distinguish it from a verified absence. This avoids callers interpreting the error as proof they can safely submit again. [Queue-add verification](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L955)

### P2 · Transcript growth is not proof of slash command submission

The two live commands did submit, but any write that increases transcript size makes the new `verified` flag true. A fixture with no command record, just a larger size, reproduced the false positive. Tie command verification to the command event or report raw activity without calling it verification. [Activity check](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L793)

### P3 · The recovery hint names a command that does not exist

`composer_not_focused` recommends `browser toggle`, which returned a usage error. The actual route is `browser pane`. [Recovery hint](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L130)

## What changed since the last review

| Previous finding | v1.3.0 result |
| --- | --- |
| Browser page retains focus through send | Non-editable page blocked live. Editable Browser field still reproduced misdelivery |
| Slash and Compact stop at autocomplete | Both submitted live after double Enter. The verification flag still accepts unrelated activity |
| Queue-add uses plain Enter and checks nothing | Cmd+Enter queued the test message in the app. The CLI could not verify delivery during compaction |
| Wait reports success with no reply | Fixed in the release fixture with `no_reply` |
| Effort shortcut unverified | Documented as a limitation in this release |

## Scope

The live rerun focused on the changed routes and first-round findings. The 27-command dry-run sweep repeated across the full tagged surface. Unchanged shortcut outcomes from the first round were not marked as live passes for this release. The unreplied-turn case was checked in isolation to avoid staging overlapping submissions. Other sessions, account and app settings, CLI source, and Git history were left alone. The temporary app session was retained, the loopback fixture was closed, and the test repo remained clean.

## Resolution (v1.4.0)

| Finding | Verified against the code | Action in v1.4.0 |
| --- | --- | --- |
| P1 · A Browser text field receives the prompt | Confirmed: only the role was checked | Fixed on macOS: the address of the page holding the focused control is read; a page that is not Claude's own interface stops the run. Checked before paste and again before Enter. Not run live |
| P2 · Queue verification fails while the app holds the message | Confirmed: the transcript had no queue record | Fixed: reported as `verified: null`, `delivered: "unknown"` with a do-not-resend note, not as an error |
| P2 · Transcript growth is not proof of a slash command | Confirmed | Fixed: `verified` is true only when the command's own record is found; other activity gives `verified: null` |
| P3 · Hint names `browser toggle` | Confirmed | Fixed: `browser pane` |

