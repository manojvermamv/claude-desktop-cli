# Changelog

## 1.5.1 - 2026-12-09

A sixth review ([REVIEW-1.5.0.md](REVIEW-1.5.0.md)) ran v1.5.0 against the live app on macOS and confirmed all
three 1.5.0 fixes: a text field in a nested frame of a Browser page is blocked before any paste, the second Enter of
`chat slash` / `chat compact` is blocked when focus moves after the first, and both commands still submit normally.

### Fixed
- **`checks.focused_role_before_paste` reported the last focus sample, not the one taken before the paste.** It now
  reports the first; `checks.focused_roles` lists every sample in order.

### Known limit, not fixed
- `chat slash` reports `verified: true` for a user message whose text starts with the literal
  `<command-name>/x</command-name>` marker. The app records a real slash command in exactly that form, so the two
  cannot be told apart from the files. It needs someone to type that marker as a prompt during the check.

### Tests
- 1 more regression test (174 passed, 2 skipped on macOS).

## 1.5.0 - 2026-12-09

Fixes for the findings of the fifth end-to-end review ([REVIEW-1.4.0.md](REVIEW-1.4.0.md)), the last of a
three-round review loop. That review confirmed live on macOS that the 1.4.0 fixes work: a text field on a
top-level Browser page is blocked, `chat queue-add` reports a visibly queued message as unknown and not as an error,
and the recovery hint names a working command.

### Fixed
- **A text field in a nested frame of a Browser page still received the prompt.** The macOS focus check now reads
  every page around the focused control, up to the top. All of them must be Claude's own interface; a frame
  (`about:srcdoc`, `about:blank`), a non-web address or an address that cannot be read stops the run with
  `composer_not_focused`. Only "no page reported at all" still counts as unknown and goes ahead.
- **`chat slash` / `chat compact` accepted a quoted command marker as proof.** `command_recorded` now needs a
  complete user record that starts with the app's command marker; an assistant message quoting it does not count.
- **The second Enter of a slash command was not guarded.** Focus is now checked before every Enter.

### Changed
- 8 more regression tests (173 passed, 2 skipped on macOS).

### Not verified
- These three fixes are covered by tests with a mocked accessibility and key layer only. No review has run v1.5.0
  against the live window.
- `chat compact` can return `verified: null` while compaction is still running: the app writes the command record
  only when it finishes (seen live in the review).

## 1.4.0 - 2026-12-09

Fixes for the findings of the fourth end-to-end review ([REVIEW-1.3.0.md](REVIEW-1.3.0.md)). That review confirmed
live on macOS that the 1.3.0 fixes work: a non-editable Browser page is blocked with `composer_not_focused`,
`chat slash context` and `chat compact` submit, and `Cmd+Enter` queues a message while Claude is working.

### Fixed
- **A text field on a page in the Browser pane could still receive the prompt.** On macOS the CLI now also reads
  the address of the web page that contains the focused control and stops with `composer_not_focused` when that page
  is not Claude's own interface. The check runs before the paste and again before Enter.
- **`chat queue-add` reported `queue_not_confirmed` while the app was holding the message in its queue.** The app
  can queue a message without writing it to the transcript. That case is now `verified: null`,
  `delivered: "unknown"` with a warning not to resend, not an error.
- **`chat slash` / `chat compact` called any transcript growth "verified".** `verified` is now true only when the
  transcript recorded that command (`command_recorded`); other activity gives `verified: null`.
- **The `composer_not_focused` hint named a command that does not exist.** It now names `browser pane`.

### Changed
- 8 more regression tests (165 passed, 2 skipped on macOS).

### Not verified
- The page-address check is covered by tests with a mocked accessibility layer only. It assumes Claude Desktop's
  own interface is served from `claude.ai` / `claude.com`.

## 1.3.0 - 2026-12-09

Fixes for the findings of the third end-to-end review ([REVIEW-1.2.0.md](REVIEW-1.2.0.md)). That review confirmed
live on macOS that the "Focus the message box" step works from the Browser address bar, the Terminal input and the
Changes pane, and that `chat stop`, `chat mention`, `side-chat open/close`, `sessions next/previous`,
`chat view-mode`, `browser select-element`, `window close-pane` and the model and permission menus work.

### Fixed
- **A page inside the Browser pane could keep keyboard focus through the focus shortcut**, so the paste and Enter
  went to that page. On macOS the CLI now reads which control has focus before pasting and stops with
  `composer_not_focused` (nothing pasted, nothing sent) when a page, not a text field, has it. Where the role cannot
  be read the send goes ahead and is still verified afterwards. Windows and Linux cannot read the role.
- **`chat slash` and `chat compact` left the command in the message box.** The first Enter only picks the command
  from the autocomplete list; the CLI now presses Enter twice and reports `transcript_activity` and `verified`
  (true or false) from the session's transcript.
- **`chat queue-add` pressed plain Enter and checked nothing.** It now presses the app's queue key (`Cmd+Enter`,
  `Ctrl+Enter` on Windows/Linux) and fails with `queue_not_confirmed` unless the exact text appears as a new queue
  entry or in the conversation.
- **`chat send --wait` returned success with `reply: null`** when the next user message closed the turn before
  Claude wrote anything. That is now the error `no_reply`.

### Changed
- `shortcuts list` has a new entry, `queue`. The `effort-menu` entry notes that it did not open the menu in the
  live check on app 18.57950.1.
- UI results include `checks.focused_role_before_paste` for commands that type into the message box.
- `CLI_ANYTHING_CLAUDE_DESKTOP_SKIP_FOCUS_CHECK=1` switches the new focus check off.
- 10 more regression tests (157 passed, 2 skipped on macOS).

### Not verified
- The focus-role check, the double Enter for slash commands and the `Cmd+Enter` queue key are covered by tests with a
  mocked key layer only. They have not been run against the live window.

## 1.2.0 - 2026-12-09

Fixes for the findings of the second end-to-end review ([REVIEW-1.1.0.md](REVIEW-1.1.0.md)), which also confirmed
live on macOS that the 1.1.0 key fix works (`Cmd+N`, `Cmd+V`, exact Unicode prompt delivery).

### Fixed
- **`chat send --wait N --no-verify` sent the prompt and then reported a usage error.** The combination is now
  rejected before anything is sent, and in `--dry-run` too.
- **A prompt could be typed into whichever field had focus** (Browser address bar, Terminal pane). Commands that type
  into the message box now press the app's "Focus the message box" shortcut first. Not yet re-verified live.
- **`chat send --wait` could return a later turn's reply.** The reply is now taken from the prompt's own turn.
- **A queued prompt was "verified" by substring against any old queue entry.** It now needs a new entry with exactly
  the same text.
- **A stale tool call in an idle session was reported as awaiting approval.** It is now `unresolved_session_idle`.
- **`-1` as an index needed `--`.** `terminal output -1`, `chat show -1`, `chat tool -1` and the other index
  commands now accept it directly.

### Changed
- `shortcuts list` has a new entry, `focus-prompt`.
- Help text notes that `shortcuts show` opens a page under Settings in current app versions, and that approval
  history cannot tell "allowed once" from "always allow".
- 8 more regression tests (147 passed, 2 skipped on macOS).

## 1.1.0 - 2026-12-09

Fixes for the five findings of an independent end-to-end review of 1.0.0 ([REVIEW.md](REVIEW.md)).

### Fixed
- **macOS key presses could lose their modifier** (`Cmd+V` arrived as `v`; `Cmd+N` did nothing). Keys are now posted
  with the modifier flags set on the key event itself. Not yet re-verified against the live window.
- **`chat send` reported success for the wrong text.** It now waits for the exact prompt to appear in the target
  session's transcript and fails with `prompt_not_delivered` (showing what was recorded instead) when it does not.
- **`chat send --wait` returned success on timeout.** It now exits 5 with a `timeout` error, like `chat wait`.
- **`app doctor` said UI automation was ready without macOS Accessibility permission.** It now reports
  `ui_library`, `ui_permission` and `ui_automation` separately.
- **A fail-safe abort printed a traceback instead of JSON.** It is now the coded error `ui_failsafe`; any unexpected
  exception keeps the JSON envelope as `unexpected_error`.
- **`approvals list -s <session>` listed calls from archived or stopped sessions as pending.** They are now under
  `unresolved`, and every pending call carries a `state`.

### Added
- Pre-flight checks before any key is sent: `ui_permission_missing`, `app_not_frontmost`.
- `chat send --verify-timeout` and `--no-verify`.
- `checks` and `verified` fields in the result of every UI-automation command.
- 15 regression tests (139 passed, 2 skipped on macOS).

## 1.0.0 - 2026-12-09

First release.
