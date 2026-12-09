# Changelog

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
