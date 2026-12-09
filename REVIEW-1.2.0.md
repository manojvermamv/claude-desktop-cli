# Claude Desktop CLI 1.2.0 end-to-end review

December 9, 2026 · Tag `v1.2.0` (`d00629b`) · macOS 26.4.1 · Python 3.12.13 · Claude Desktop 18.57950.1. Follow-up to [REVIEW-1.1.0.md](REVIEW-1.1.0.md). Live prompts were scoped to the disposable session in `e2e-test-folder`. The table uses `cli` for the installed editable entry point.

## Results

| Command | Expected | Actual | Pass/fail | Evidence |
| --- | --- | --- | --- | --- |
| Editable install with `[ui,test]`, then `cli --version` | Match the latest local tag | Package installed and CLI printed 1.2.0 | Pass | Both exited 0 |
| Installed-command pytest suite | Match the release baseline | 147 passed, 2 opt-in display tests skipped in 7.64 s | Pass | Exit 0. Includes real-data read checks and the new regression fixtures. The live checks below exercised the window separately |
| `chat send` from Browser address focus | Focus the composer and record the exact probe | `about:blank` appeared in chat and focus moved to the composer | Pass | Dry-run showed Cmd+Shift+H before paste. Exit 0, `verified: true`. App and transcript agreed |
| `chat send` from Terminal input focus | Move focus to the composer and deliver the harmless probe | `# focus-probe` appeared in chat. The composer was focused afterward | Pass | Terminal input focus was observed before the dry-run and live command. Exit 0, exact transcript match, app displayed the user message |
| `chat send --wait` from Changes focus | Move focus to the composer, record the prompt and return its reply | Selected Changes tab yielded to the composer. The exact prompt and expected reply appeared | Pass | Exit 0, `verified: true`, app showed both messages |
| `shortcuts press focus-prompt` and `chat send` while the embedded Browser page had focus | Return focus from the page and send to chat | Cmd+Shift+H left focus in a local test document. Send returned `prompt_not_delivered` and no new user message was recorded. Clicking the composer restored focus | Fail | Shortcut exited 0 with `verified: null`. Send exited 1 with `ok: false`. Accessibility and transcript agreed |
| `side-chat open`, `side-chat close`, `side-chat list` | Open and close the side pane | Open showed a focused side-chat composer and created one related record. Close announced “Closed Side chat” and the pane disappeared | Pass | Both live commands exited 0 after dry-runs. Readback showed the child record remains |
| `side-chat ask` | Ask a question through the side composer | Dry-run showed the intended sequence. A live send would target the separate related record created by `side-chat open` | Dry-run only | The one-session rule excludes a prompt to the child |
| `sessions next`, `sessions previous` | Navigate away and return | Next showed another view. Previous returned to the disposable session. No input was sent to the other session | Pass | Both exited 0. Active view verified in the app and temp record still resolved |
| `sessions close` | Close the temp view and retain the session | CLI reported dispatch and record remained intact. The next accessibility snapshot still showed the same session | Unverified view closure | Exit 0, `verified: null`. A transient close and reopen could not be excluded |
| `chat stop` during a long tool-free reply | Interrupt generation | The reply stopped after 307 numbered lines and the session became idle | Pass | Exit 0. App no longer showed a Stop button. `chat show last-assistant` reported `aborted: true` |
| `chat queue-add` while busy | Record a queued message | CLI reported dispatch. The app briefly showed the text and later put it back in the composer. No matching queue event or transcript message was found | Fail to verify queue delivery | The busy composer advertised Cmd+Enter to queue. Dry-run used plain Enter. `chat queue` did not show the probe. The first Stop and short timing window limit attribution |
| `chat slash context`, `chat compact` | Run each slash command | Both left command tokens in the composer and did not submit | Fail | Exit 0 with `verified: null`. App showed `context` and `compact` still in the prompt. Latest recorded user message stayed unchanged. Test drafts cleared |
| `chat mention notes.txt` with a tool-free probe | Submit a recognized file mention | App rendered the file as a mention and the expected reply arrived | Pass | Exit 0, exact prefix in the readback, app showed the mention as a button |
| `chat model`, `chat permission-mode`, `chat plan-mode` | Open menus without selecting any item | Model menu opened. Both permission commands opened the Manual menu with Plan listed. No choice made | Pass for opening | Each exited 0 after dry-run. CLI readback still showed the same model and Manual mode |
| `chat effort` | Open the effort picker | CLI reported dispatch, but the observed app stayed in the composer and no separate effort menu appeared | Fail to verify | Cmd+Shift+E preview, exit 0, `verified: null`; stored effort was unchanged |
| `chat view-mode` | Cycle transcript display | App showed “Transcript view: Thinking”. Two more dry-run/live actions restored Normal | Pass in app, unavailable in readback | Exit 0. `sessions show.view_mode` remained null |
| `chat accept-suggestion` | Accept a visible suggestion | Entered Tab on the empty composer. There was no visible suggestion to accept | Blocked precondition | Exit 0, `verified: null`. No success claim |
| `browser select-element` | Activate selector on a harmless page | On a loopback-only fixture the app's Select element toggle became active. Escape cleared it, and the fixture was shut down | Pass in app, unavailable in readback | Exit 0. Browser history returned no selector state |
| `window close-pane`, `window leave-split` | Close Changes and exit a two-session split | Changes disappeared. Leave-split was dispatched with no two-session split to leave | Pass for close, split unverified | Both exited 0 and window state decoded. Did not open a second full session for the split precondition |
| `chat send --wait --no-verify` | Reject before dispatch | Dry-run and live both returned usage error. Latest user UUID was unchanged and the app showed no test prompt | Pass | Exit 2, `ok: false`, `usage_error` |
| `terminal output -1`, `chat show -1`, `chat tool -1` | Accept a negative index without `--` | All three returned the last item | Pass | All exited 0. Latest message and tool were cross-checked in the app |
| Approval probe, `sessions status`, `approvals list`, `chat tool -1`, `terminal output -1` | Detect a real request and record the user's decision | Session showed `needs_input`; one pending Bash call showed `awaiting_approval`. User chose Allow once. Pending cleared and the Perl probe returned its marker | Pass | CLI recorded `accept`, `user_temporary`, `grantScope: once`. Output matched the app. No approval action by the reviewer |
| Isolated unreplied-turn replay | A wait without a reply should signal the actual outcome | Returned exit 0, `verified: true`, `reply: null` after a later user prompt closed the first turn | Fail | Click fixture invoked real turn selection with a synthetic transcript |

## Findings

### P1 · Embedded Browser content can retain focus through send

The focus shortcut redirected the Browser address field, Terminal input and Changes pane in the live app. It failed when the Browser's embedded page itself owned focus. The same verified foreground app and session accepted the key sequence, but the composer stayed empty and send returned `prompt_not_delivered`. The test page had no text field and a manual click on the composer restored focus. The code checks the foreground application and assumes the composer gained focus after a delay. Verify the actual control before paste and Enter, and fail before sending if focus is unknown. [Send sequence](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L770) · [Foreground check](claude-desktop/agent-harness/cli_anything/claude_desktop/core/ui.py#L94)

### P2 · Slash and Compact stop at the autocomplete step

In this Claude version, the single Enter after pasted slash text selected a command token. Both commands then returned success with an unsubmitted draft. Handle slash command entry separately from normal prompts and confirm submission before reporting an outcome. [Slash handler](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L922) · [Compact handler](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L937)

### P2 · Queue-add dispatches plain Enter with no delivery check

The live app advertised Cmd+Enter for queueing, while the command reused the ordinary send sequence. The probe never appeared in the transcript queue or as a recorded user message. Stop and queue overlapped, so this run does not establish whether a transient UI queue was emptied by Stop. Use the busy composer action and verify a new queue entry or transcript message before claiming delivery. [Queue handler](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L914)

### P2 · Wait can report success for a turn that never produced a reply

A fixture with the verified first user message followed immediately by the next user's message returned `ok: true` with `reply: null`. The new selection correctly avoids the later reply, but treats the next user message as completion even when the requested turn has no assistant text. Surface an explicit no-reply or interrupted outcome. [Turn reply selection](claude-desktop/agent-harness/cli_anything/claude_desktop/claude_desktop_cli.py#L808)

### P3 · Effort shortcut outcome remains unverified

Cmd+Shift+E returned a successful dispatch while focus stayed in the composer and the stored effort stayed the same. The model and permissions shortcuts did open their respective menus in the same session. Recheck where effort is exposed in the supported app build before treating this shortcut as working. [Shortcut table](claude-desktop/agent-harness/cli_anything/claude_desktop/core/shortcuts.py#L36)

## What changed since the last review

| Previous finding | v1.2.0 result |
| --- | --- |
| Invalid `--wait --no-verify` combination sent before rejecting | Fixed live and in dry-run |
| Composer focus not checked | Mitigation passed from the Browser address field, Terminal input and Changes tab. Embedded Browser document reproduced a remaining focus problem |
| Later-turn reply and old queue substring accepted | Release fixtures passed. Ordinary wait returned the intended live reply. Concurrent turn/queue attribution was not repeated live. The no-reply completion case above was reproduced in isolation |
| Idle process reported stale call as pending | Release regression fixture passed. Genuine waiting call and its resolution were verified live. No stale idle call was present in this disposable session |
| Negative indices required an option separator | Fixed live for terminal output, chat show and chat tool |

## Scope

macOS only. No app settings were changed. The alias for opening the keyboard-shortcuts Settings page was not reopened. Live side-chat asking was skipped because the app created a separate child record on opening the pane. No full two-session split or suggestion was available for the positive checks. Report excludes other session identifiers, titles and messages. CLI source and Git history were left untouched. The disposable repo remained clean.

## Resolution (v1.3.0)

| Finding | Verified against the code | Action in v1.3.0 |
| --- | --- | --- |
| P1 · Browser page keeps focus through send | Confirmed: only the frontmost app was checked | Fixed on macOS: the focused control's role is read before paste; a page role stops the run with `composer_not_focused`. Unknown role still proceeds and is verified afterwards. Not run live |
| P2 · Slash and Compact stop at autocomplete | Confirmed: one Enter, no check | Fixed: Enter is pressed twice and `transcript_activity` / `verified` are reported. Not run live |
| P2 · Queue-add uses plain Enter, no check | Confirmed | Fixed: uses `Cmd+Enter` and fails with `queue_not_confirmed` unless a new exact queue entry or message appears. Not run live |
| P2 · Wait reports success without a reply | Confirmed | Fixed: error `no_reply` |
| P3 · Effort shortcut unverified | Shortcut comes from the app's key table; no way to verify from files | Not fixed. Documented as not working on app 18.57950.1 |

