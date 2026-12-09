# Changelog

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
