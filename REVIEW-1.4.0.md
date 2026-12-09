# Claude Desktop CLI 1.4.0 end-to-end review

December 9, 2026 · Tag `v1.4.0` (`946adb2`) · macOS 26.4.1 · Python 3.12.13 · Claude Desktop 18.57950.1. Third and final round of the review loop. Follow-up to [REVIEW-1.3.0.md](REVIEW-1.3.0.md).

## Results

| Command | Expected | Actual | Pass/fail | Evidence |
| --- | --- | --- | --- | --- |
| Editable install with `[ui,test]`, then `cli --version` | Match the tagged release | Installed and printed 1.4.0 | Pass | Both exited 0 |
| Installed-command pytest suite | Match the release baseline | 165 passed, 2 opt-in display tests skipped in 9.11 s | Pass | Exit 0, 167 collected. Real data reads and release regression tests ran |
| `chat send` from the Browser address field, Terminal input, and Changes tab | Move focus to the composer and record the exact probe | A new exact user message appeared from all three starting points. The Terminal test used only `# focus-probe`. Changes also returned `CHANGES-140` | Pass | Dry-run and live for each. All exited 0 with `verified: true` and role `AXTextArea`. Accessibility and the transcript agreed |
| `chat send` from an editable field on a top-level loopback page | Stop before pasting into a Browser field | `composer_not_focused`, with `AXTextField` and `in_browser_page: true`. The targeted HTML field stayed empty | Pass | Exit 1 and `ok: false`, no new user message. New hint named the working `browser pane` toggle |
| `chat send` from an editable field in a nested loopback frame | Also block focus inside a nested Browser page | Exact test marker appeared in the nested input. CLI returned `prompt_not_delivered` after the paste | Fail | Exit 1, `ok: false`, unchanged latest chat message. The app's accessibility tree identified the nested document as `about:srcdoc` |
| `chat slash context` | Submit and identify the command's own record | Claude rendered the context visualization. CLI reported `command_recorded: true` and `verified: true` | Pass | Exit 0, displayed slash invocation and new trace matched |
| `chat compact` | Submit, distinguish app activity from a command record | The app showed `/compact` and started compaction. CLI returned `transcript_activity: true`, `command_recorded: false` and `verified: null` during its observation window | Pass for submission and honest unknown status | Exit 0 and `ok: true`. Compaction visibly ran. CLI withheld confirmation because it did not find the expected marker before timing out |
| `chat queue-add` near the end of compaction | Record or truthfully report delivery state | CLI returned `verified: true`, `delivered: recorded`. Claude displayed the probe and its `QUEUE-140` reply | Pass | Exit 0. Session was busy before dispatch, and the exact prompt entered the transcript before the verification window ended |
| `chat queue-add` while a longer reply was actively streaming | Return unknown if live queue is visible but disk cannot verify it | App showed one queued message with the exact probe. CLI returned `verified: null`, `delivered: unknown` and a warning against resending. The original message later ran and returned `BUSY-QUEUE-140` | Pass | Exit 0, `ok: true`. App showed queue and eventual reply. Exact user text matched the transcript without a retry |
| Scoped status, approvals, last tool and terminal output after the awk probe | Surface a real approval and record the user's decision | `needs_input` and one Bash call in `awaiting_approval`. The user chose Allow once. Pending cleared and the marker appeared in tool output and the app | Pass | CLI recorded `accept`, `user_temporary`, `grantScope: once` |
| All 27 tagged UI commands in dry-run | Preview every tagged route without dispatch | All 27 previews returned `executed: false` | Pass for preview | Exit 0 and `ok: true` for each |
| Slash marker inside a synthetic assistant record | Ignore records that merely quote the command marker | CLI reported `command_recorded: true`, `verified: true` for an assistant text record with no command invocation | Fail | Isolated Click invocation used real CLI verification against a synthetic transcript fragment |

## Findings

### P1 · The focus guard still permits paste into a nested Browser input

The top-level editable HTTP page was blocked live. An editable control inside its nested document still received the full marker, and the intended chat stayed unchanged. The macOS probe stops at the nearest web area. The guard treats non-HTTP URLs and unreadable URLs as permitted, and the accessibility view displayed `about:srcdoc` for the focused nested document. Identify the actual composer in the intended session, or reject inputs whose ancestry cannot establish that identity. [Focused web ancestor](claude-desktop/agent-harness/cli_anything/claude_desktop/plat/macos.py#L95) · [Page classification](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L124)

### P2 · Slash verification can still mistake quoted output for a command

The new check finds a command marker anywhere in the raw appended transcript bytes. A synthetic assistant message quoting the marker set `command_recorded: true` and `verified: true`. Parse complete records and require the app's command representation in the appropriate user or system record. [Command verification](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L812)

### P2 · Slash submission's second Enter has no composer check

The release checks before paste and before the first Enter. The dry-runs for `chat slash` and `chat compact` show an unchecked second Enter after the autocomplete delay. The frontmost application is still checked, but the focused control could change within it. Check the actual input before the final submit and handle the autocomplete transition separately. Both slash commands submitted in the observed live tests. No late focus change was staged. [Key sequence](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L779)

## What changed since the last review

| Previous finding | v1.4.0 result |
| --- | --- |
| Ordinary Browser input received a prompt | Top-level foreign HTTP input blocked live. Nested editable control still reproduced misdelivery |
| Real queue submission returned a misleading error | Fixed live. CLI returned unknown for a visibly queued prompt and the original later ran |
| Any transcript growth was treated as proof of a command | Unrelated growth without the marker no longer verifies in the release fixture. Context verified live. A quoted marker still passes the new check in isolation |
| Focus-recovery hint used an invalid command name | Fixed live. Error now points to the working `browser pane` toggle |

## Scope

macOS only. This round repeated the live focus, queue, slash and approval checks for changed routes and the full tagged dry-run sweep. Untouched shortcuts exercised in [the first round](REVIEW-1.2.0.md) were not carried forward as live passes for 1.4.0. Side-chat asking and a positive two-session split remained outside the one-session boundary. No suggestion was available in the first-round check. The temporary loopback fixture was closed. No approval was taken by the reviewer, and no app settings, CLI source, or Git history were changed by the reviewer. The disposable Git working tree stayed clean and the temp session was retained.

## Resolution (v1.5.0)

| Finding | Verified against the code | Action in v1.5.0 |
| --- | --- | --- |
| P1 · Nested Browser input still receives the paste | Confirmed: the probe stopped at the nearest web area and allowed non-HTTP addresses | Fixed on macOS: every page around the focused control is read, and all must be Claude's own interface. Frames, non-web and unreadable addresses stop the run. Not run live |
| P2 · Quoted marker passes slash verification | Confirmed: raw substring search | Fixed: needs a complete user record that starts with the command marker |
| P2 · Second Enter unguarded | Confirmed | Fixed: focus is checked before every Enter |

