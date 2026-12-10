# TEST.md - cli-anything-claude-desktop

## Part 1: Test plan (written before the tests)

### Test inventory

| File | Planned | Needs |
|---|---|---|
| `test_core.py` | about 75 unit tests | nothing (synthetic data, runs in CI on all three OSes) |
| `test_full_e2e.py` - `TestCLISubprocess` | about 14 | the installed command; synthetic data |
| `test_full_e2e.py` - `TestClipboard` | 3 | marker `needs_clipboard` |
| `test_full_e2e.py` - `TestRealApp` | about 8 | marker `real_app`: a real Claude Desktop install with session data |
| `test_full_e2e.py` - `TestRealDisplay` | 2 | marker `real_display`: sends real key presses; opt in with `CLAUDE_DESKTOP_UI_E2E=1` |

### Markers

- `real_app` - fails (does not skip) when Claude Desktop or its data is missing.
- `real_display` - sends input to the app window. Skipped unless `CLAUDE_DESKTOP_UI_E2E=1`, because it types into whatever session is open.
- `needs_clipboard` - needs `pbcopy`, PowerShell, `wl-copy`, `xclip` or `xsel`.

CI runs `-m "not real_app and not real_display and not needs_clipboard"`.

### Unit test plan

| Module | What is tested | Edge cases |
|---|---|---|
| `plat/` | combo translation per OS, data / log / install path candidates per OS, env overrides, `describe()` has the same keys on every OS, clipboard newline handling on Windows, Wayland detection | unknown OS, Wayland without XWayland, no display |
| `core/store.py` | list, search, filter, sort, group, resolve by id / prefix / title / latest, status derivation, pins, sections, presets, window state | ambiguous ref, missing ref, no data folder, credential files refused |
| `core/transcript.py` | message order, merging split assistant records, tool result linking, pending tools, code blocks, search, queue, task list, plan, usage, commands, browser actions, checkpoints | half-written line, sidechain records, empty transcript, index out of range |
| `core/gitops.py` | status, changed files, diff with untracked files, discard, commit, branches, log (real `git` in a temp repo) | not a repository, nothing to commit |
| `core/export.py` | markdown, text, json, zip | existing file without `--overwrite`, unknown format |
| `core/session.py` | use, undo, redo, persistence, locked save | empty history |
| `core/project.py` | project list, file tree with forward slashes, path containment, launch.json | path escape, bad JSON |
| `core/ui.py` | step translation per OS in dry-run, execution against a fake backend, refusal on Wayland, refusal when the app is missing | unknown step |
| `claude_desktop_cli.py` | every command has `--help` and `--json`; JSON envelope; not-automatable and human-only commands fail with exit codes 3 and 4; confirmation gates; identical JSON keys under each forced OS | no session selected |

### E2E plan

- **Subprocess, synthetic data**: run the installed `cli-anything-claude-desktop` (resolved with `_resolve_cli`) against a generated data folder: list, read in order, per-turn view, export to a real file and verify its content and zip structure, diff of a real git repo, dry-run of UI commands, error envelopes.
- **Real app (`real_app`)**: the real install is found and its version read; real sessions are listed; the newest real transcript is parsed; a real export is written and verified (zip magic bytes `PK`, members; markdown contains each prompt); a deep link is built for a real session.
- **Real display (`real_display`)**: focus the app and press the harmless "show keyboard shortcuts" shortcut.

### Realistic workflows

1. **Review a session's work** - simulates an agent auditing another session. `sessions list` -> `chat turns` -> `chat tools` -> `chat tool N` -> `changes files` -> `changes diff`. Verified: order of prompts, tool results linked to calls, diff contains the edited line.
2. **Hand a transcript to someone** - `chat export` (markdown, json, zip) and `chat copy-transcript`. Verified: files exist, size > 0, zip structure, every prompt present.
3. **Find the session that needs me** - `sessions list --status needs_input`, `approvals list`, `approvals show`. Verified: the pending tool call and its input are reported; `approvals approve` refuses.
4. **Scroll a long conversation** - `chat read` top to bottom, `--reverse`, `--offset/--limit` pages. Verified: pages join to the full list; reverse is the exact mirror.
5. **Cross-platform shape** - the same commands under forced macOS, Windows and Linux backends. Verified: identical JSON keys; shortcuts translated.

## Part 2: Results

Run on macOS 26.4.1 (arm64), Python 3.12, Claude Desktop 18.35363.2, against the installed command:

```
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest -v --tb=no -s
```

```
============================= test session starts ==============================
platform darwin -- Python 3.12.13, pytest-9.2.0, pluggy-1.7.0 -- <project>/.venv/bin/python
cachedir: .pytest_cache
rootdir: <project>/claude-desktop/agent-harness
configfile: pytest.ini
testpaths: cli_anything/claude_desktop/tests
collecting ... [_resolve_cli] Using installed command: <project>/.venv/bin/cli-anything-claude-desktop
collected 126 items

cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[cmd+n-ctrl+n] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[cmd+shift+d-ctrl+shift+d] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[cmd+option+1-alt+1] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[cmd+ctrl+w-ctrl+alt+w] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[ctrl+`-ctrl+`] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[ctrl+tab-ctrl+tab] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[esc-esc] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[cmd+;-ctrl+;] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_translate_combo[cmd+\\-ctrl+\\] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_primary_modifier PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_unknown_os_fails_clearly PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_macos_paths PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_windows_paths_use_appdata PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_linux_paths_use_xdg PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_env_overrides PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_describe_same_keys_everywhere[macos] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_describe_same_keys_everywhere[windows] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_describe_same_keys_everywhere[linux] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_linux_wayland_without_x_is_unsupported PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_linux_no_display_is_unsupported PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_linux_x11_supported PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_windows_clipboard_newlines PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_linux_is_marked_beta PASSED
cli_anything/claude_desktop/tests/test_core.py::TestPlatform::test_require_app_error_names_os PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_list_hides_archived_by_default PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_sort_recency_and_name PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_filter_query_project_status_pinned PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_bad_filters_fail PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_group_by_project PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_find_record_forms PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_find_record_errors PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_status_values PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_working_status_from_process PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_detail_and_link PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_prefs_presets_sections_window PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_credential_file_is_refused PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_no_data_folder PASSED
cli_anything/claude_desktop/tests/test_core.py::TestStore::test_iso PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_order_and_roles PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_split_assistant_records_are_merged PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_sidechain_and_half_line_ignored PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_tool_results_linked PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_message_refs PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_code_blocks PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_search PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_queue PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_todos_follow_advance PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_usage PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_commands_browser_checkpoints_titles PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_pending_tool_calls PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_empty_transcript PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_public_shapes PASSED
cli_anything/claude_desktop/tests/test_core.py::TestTranscript::test_markdown_has_every_prompt_in_order PASSED
cli_anything/claude_desktop/tests/test_core.py::TestGit::test_clean_status PASSED
cli_anything/claude_desktop/tests/test_core.py::TestGit::test_changes_and_diff PASSED
cli_anything/claude_desktop/tests/test_core.py::TestGit::test_discard_keeps_untracked PASSED
cli_anything/claude_desktop/tests/test_core.py::TestGit::test_commit_log_branches PASSED
cli_anything/claude_desktop/tests/test_core.py::TestGit::test_not_a_repo PASSED
cli_anything/claude_desktop/tests/test_core.py::TestGit::test_missing_folder PASSED
cli_anything/claude_desktop/tests/test_core.py::TestExport::test_markdown_text_json PASSED
cli_anything/claude_desktop/tests/test_core.py::TestExport::test_zip_structure PASSED
cli_anything/claude_desktop/tests/test_core.py::TestExport::test_refuses_overwrite_and_bad_format PASSED
cli_anything/claude_desktop/tests/test_core.py::TestSessionState::test_use_undo_redo_persist PASSED
cli_anything/claude_desktop/tests/test_core.py::TestSessionState::test_locked_save_overwrites_cleanly PASSED
cli_anything/claude_desktop/tests/test_core.py::TestProject::test_list_projects PASSED
cli_anything/claude_desktop/tests/test_core.py::TestProject::test_file_tree_uses_forward_slashes PASSED
cli_anything/claude_desktop/tests/test_core.py::TestProject::test_resolve_in_blocks_escape PASSED
cli_anything/claude_desktop/tests/test_core.py::TestProject::test_info_and_launch PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_dry_run_translates_per_os[macos-cmd+;] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_dry_run_translates_per_os[windows-ctrl+;] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_dry_run_translates_per_os[linux-ctrl+;] PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_dry_run_env PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_execution_order_against_fake_backend PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_refuses_when_ui_unsupported PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_unknown_step_and_shortcut PASSED
cli_anything/claude_desktop/tests/test_core.py::TestUI::test_shortcut_table PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_every_command_has_help_and_json PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_group_per_area PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_ui_commands_are_tagged PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_json_envelope PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_json_flag_after_command PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_no_session_selected PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_use_then_default_session PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_scrolling PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_turns PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_verbose_view_expands_tools PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_not_automatable_commands_fail_clearly PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_human_only_commands_fail_clearly PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_confirmation_gates PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_ui_command_dry_run PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_approvals_list_and_show PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_read_only_groups PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_same_json_shape_on_every_os PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_ui_command_on_wayland_names_os_and_reason PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_app_missing_error_names_os PASSED
cli_anything/claude_desktop/tests/test_core.py::TestCLI::test_human_output_is_text PASSED
cli_anything/claude_desktop/tests/test_core.py::test_prompt_from_another_session_is_a_turn PASSED
cli_anything/claude_desktop/tests/test_core.py::test_diff_outside_a_repo_is_a_clear_error PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_module_entry_point PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_list_json PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_read_every_prompt_and_reply_in_order PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_scroll_top_to_bottom_and_back PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_export_real_files 
  Markdown: <tmp>/pytest-15/test_export_real_files0/out/t.md (637 bytes)
  Zip: <tmp>/pytest-15/test_export_real_files0/out/t.zip (1,988 bytes)
PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_git_workflow PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_pending_approval_is_visible_but_not_approvable PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_ui_dry_run_never_touches_the_app PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_error_envelope_and_exit_codes PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_usage_error_is_json_too PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_no_data_folder_message PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_repl_runs_commands PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestCLISubprocess::test_same_output_under_forced_backends PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestClipboard::test_copy_message PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestClipboard::test_copy_code_block PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestClipboard::test_copy_transcript PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_app_is_found 
  App: /Applications/Claude.app version 18.35363.2
PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_backend_module PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_real_sessions_listed PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_real_transcript_parses PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_real_export_is_valid 
  Zip: <tmp>/pytest-15/test_real_export_is_valid0/real.zip (1,376,266 bytes)
  Markdown: <tmp>/pytest-15/test_real_export_is_valid0/real.md (46,963 bytes)
PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_real_read_commands PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_real_logs PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealApp::test_credentials_never_appear PASSED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealDisplay::test_focus_app SKIPPED
cli_anything/claude_desktop/tests/test_full_e2e.py::TestRealDisplay::test_show_shortcuts_panel SKIPPED

======================= 124 passed, 2 skipped in 12.75s ========================
```

### Summary

| | Count |
|---|---|
| Collected | 126 |
| Passed | 124 |
| Skipped | 2 (`TestRealDisplay`: sends key presses to the app window; opt-in) |
| Failed | 0 |
| CI subset (`-m "not real_app and not real_display and not needs_clipboard"`) | 113 passed |

### What needs what

| Tests | Real app | Real display | Ran here |
|---|---|---|---|
| `test_core.py` (98) | no | no | yes |
| `TestCLISubprocess` (15) | no | no | yes |
| `TestClipboard` (3) | no | system clipboard | yes (macOS `pbcopy` / `pbpaste`) |
| `TestRealApp` (8) | yes | no | yes |
| `TestRealDisplay` (2) | yes | yes | **no** |

### Coverage notes and gaps

- The UI-automation commands are covered by dry-run and fake-backend tests only. They were not run against the live window, because Claude cannot be given control of its own application.
- Windows and Linux were not run on a machine. The same unit tests exercise the Windows and Linux backends by forcing them on macOS (path candidates, shortcut translation, clipboard newline handling, Wayland refusal, identical JSON shapes). The GitHub Actions matrix is written but has not run: this folder is not a Git repository with a remote.
- `git push`, `git pr-create` and `git pr-status` are covered only up to the confirmation gate (`gh` is not installed here and pushing needs approval).
- `files open` and `files reveal` are not executed in tests because they launch other programs.
- Clipboard tests overwrite the system clipboard while they run.

### Live end-to-end run on a temporary session (macOS, 2026-12-09)

A temporary session ("TEMP e2e check for claude-desktop CLI") was started from the app's own session tools, and prompts were sent to it the same way. The CLI did all the reading. Nothing below used UI automation.

| Step | How it was checked | Result |
|---|---|---|
| Create temp session, prompt 1 (text + python code block) | `sessions show`, `chat turns` | pass |
| Prompt 2 (Read + Edit on `e2e-test-folder/notes.txt`) | `chat wait` returned `DONE-2`; `chat tools` listed Read, Edit | pass |
| Prompt 3 (Unicode line + bash code block) | `chat wait` returned the exact text incl. `café ✓ 日本語 🚀` | pass |
| Whole conversation top to bottom, bottom to top, and 2 at a time | `chat read`, `--reverse`, `--offset/--limit` gave the same 8 messages | pass |
| Same content as the app | compared with the app's own transcript listing: 3 prompts, 3 replies, Read and Edit calls, same order | pass |
| Copy message / both code blocks / full transcript | clipboard read back with `pbpaste`, exact match | pass |
| Export | `chat export` (markdown) and `sessions export --format zip` (zip integrity checked) | pass |
| Expand a tool call | `chat tool 2` showed input, result and the accept decision | pass |
| View the diff | `changes diff --dir e2e-test-folder --scope uncommitted` showed `+edited by e2e` | pass |
| Browser pane page | `browser history` on the driving session showed `https://example.com` | pass |
| Pending tool approval (prompt 4, a Bash command) | `sessions status` = `needs_input`; `approvals list` showed the command | pass |
| Approve the request | `approvals approve` exits 4 by design. The user approved it in the app; the CLI then showed the decision (`accept`), the output `approval-probe-4`, the reply `DONE-4`, and 0 pending | pass (approval by a person) |
| Close and delete the temp session | deleted through the app with the user's confirmation; `sessions show` then returns `session_not_found` and `sessions deleted` lists it | pass |
| Retry, edit, rewind, fork | commands exit 3 (`not_automatable`) | not automatable |
| Side chat open / ask | dry-run only; `side-chat list` showed the session relation | not live-verified |
| Send prompt / stop through the CLI itself (`chat send`, `chat stop`) | dry-run only | not live-verified |

Bugs this run found and fixed:

1. A prompt sent by another session is stored as a meta record with `origin.kind == "peer"`; the CLI merged it into the previous turn. Fixed; regression test added.
2. `changes files` / `changes diff` in a session folder that is not a Git repository printed git usage text. Now `not_a_git_repo`, with a new `--dir` option for a repository in a subfolder; test added.
3. `changes` with scope `all` compared against the merge base; the app compares the working tree with the base branch. Fixed (378 files on a real repository, same as the app's log).

The app reported this session as `unread` where the CLI said `idle`: the unread mark is not in the files the CLI reads.

### v1.1.0 (2026-12-09): fixes from the independent review

An independent agent reviewed v1.0.0 on this machine with Accessibility permission and ran two UI commands live (`REVIEW.md` in the repository root). Both failed: `sessions new` had no effect and `chat send` delivered `v` instead of the prompt, while reporting success. All five findings were fixed in v1.1.0.

| | Count |
|---|---|
| Collected | 141 |
| Passed | 139 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |
| CI subset | 128 passed |

New tests (`TestUISafety`, `TestSendVerification`, `TestApprovalsScope`, `TestEnvelope`) cover: no keys without permission, no keys when another app is in front, fail-safe as a coded error, macOS key events carrying modifier flags, `prompt_not_delivered` when the wrong text is recorded (the exact failure from the review), timeout as exit 5, stale tool calls reported as unresolved, and the JSON envelope for unexpected exceptions.

Not verified: the new macOS key path uses a mocked key layer in tests. It has not been re-run against the live Claude Desktop window.

### v1.2.0 (2026-12-09): fixes from the second review

The second review (`REVIEW-1.1.0.md`) confirmed live on macOS that v1.1.0's key fix works: `sessions switch`, `sessions new`, `chat send` with an exact Unicode prompt, `app focus`, `shortcuts show`, and the Changes, Terminal and Browser pane toggles all had the expected effect in the real app. It found five further problems; all are addressed in v1.2.0.

| | Count |
|---|---|
| Collected | 149 |
| Passed | 147 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |
| CI subset | 136 passed |

New tests (`TestReview110`): bad flag combination rejected before sending, focus shortcut pressed before paste (and not for the side chat), reply taken from the prompt's own turn, old queue entry not accepted, new exact queue entry accepted, stale call on an idle process reported as unresolved, negative index without `--`.

Not verified: the "Focus the message box" step has not been run against the live window.


### v1.3.0 (2026-12-09): fixes from the third review

The third review (`REVIEW-1.2.0.md`, by another agent against the live app) passed the focus step from the Browser address bar, Terminal input and Changes pane, and found five problems. Four are fixed in v1.3.0; the fifth (`chat effort`) is documented as not working on app 18.57950.1.

| | Count |
|---|---|
| Collected | 159 |
| Passed | 157 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |
| CI subset | 146 passed |

New tests (`TestReview120`): page focus stops before paste, text or unknown focus goes ahead, the focus check can be switched off, other platforms report unknown focus, slash presses Enter twice and reports transcript activity, a slash command left in the box is `verified: false`, queue-add uses the queue key and confirms a new entry, queue-add without an entry is `queue_not_confirmed`, a wait on a turn without reply is `no_reply`.

Not verified: all four fixes use a mocked key layer in tests and have not been run against the live Claude Desktop window.

### v1.4.0 (2026-12-09): fixes from the fourth review

The fourth review (`REVIEW-1.3.0.md`) confirmed live that the v1.3.0 fixes work for a non-editable Browser page, for `chat slash context` / `chat compact`, and that `Cmd+Enter` queues a message. It found four further problems; all are addressed in v1.4.0.

| | Count |
|---|---|
| Collected | 167 |
| Passed | 165 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |

New tests (`TestReview130`): a field in a Browser page stops before paste, focus is checked again before Enter, Claude's own page or an unknown page goes ahead, the hint names a command that exists, unrelated transcript growth is not verification, a queued message not seen in the files is `unknown` and not an error.

Not verified: the page-address check uses a mocked accessibility layer in tests and has not been run against the live window.

### v1.5.0 (2026-12-09): fixes from the fifth review

The fifth review (`REVIEW-1.4.0.md`) confirmed live that the v1.4.0 fixes work for a top-level Browser page field, for queue reporting and for the hint. It found three further problems; all are addressed in v1.5.0.

| | Count |
|---|---|
| Collected | 175 |
| Passed | 173 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |

New tests (`TestReview140`): a nested, unknown or non-Claude page stops before paste, no page reported goes ahead, every Enter of a slash command is guarded, a quoted marker in an assistant or user sentence is not the command, a command record with text blocks counts and a cut line does not.

Not verified: no review has run v1.5.0 against the live Claude Desktop window.

### v1.5.1 (2026-12-09): after the sixth review

The sixth review (`REVIEW-1.5.0.md`) ran v1.5.0 live and passed all three of its fixes (nested frame blocked, second Enter guarded, normal slash commands still submit). It found two minor problems in fixtures; one is fixed, one is documented as a limit.

| | Count |
|---|---|
| Collected | 176 |
| Passed | 174 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |

New test (`TestReview150`): the reported pre-paste role is the first focus sample, and all samples are listed in order.

### v1.6.0 (2026-12-10): fixes from a field report on v1.5.1

| | Count |
|---|---|
| Collected | 215 |
| Passed | 213 |
| Skipped | 2 (`TestRealDisplay`, opt-in) |

New tests (`TestReport151`): a new session in a folder uses the app's link and needs no key; project, preset, file and prefill options; draft, trust and the created session id are reported; `sessions workspaces`; reasons and start time for `needs_input`, including an untrusted folder and an unknown dialog; dialogs read from a window tree; the fork prefix; the fail-safe check before typing; the message after an abort; a filled message box and a lost paste stop the send; reading and clearing the message box; `window screenshot`; the repository inside a session folder; unknown usage is null; the usage total; `app doctor` permission details.

New tests (`TestCompat`): healthy data has no failure; a renamed record field fails and names the affected commands (`--strict` exits 1); an unknown process state warns and an unreadable transcript fails; a missing marker in the app's code fails; the baseline notices an update and is not saved when a check fails; the message-box check.

New tests (`TestCompatFix`): a renamed transcript-id field breaks `chat read`, `--fix` maps it back and `chat read` works again while the app's files stay byte-identical; a renamed folder field is mapped, and two equal candidates are not guessed; a record without `sessionId` is listed by its file name; a renamed message box is learned; a moved shortcut is set and reset by hand.

Run live on macOS, read-only (2026-12-10, app 18.57950.1): `window screenshot` wrote a 1365x753 window picture; `window dialogs` read 771 elements and found no dialog; `window find Prompt` found the message box; `chat composer --no-focus` read the empty message box without a key press; `sessions status --dialogs`; `app doctor`; `app compat` (result pass, 23 checks passed; the window check was unknown where the command had no input permission).

The seventh review (`REVIEW-1.6.0.md`, app 18.57950.2) then ran the link, the message-box commands, the paste checks and the dialog reader live; see its results table.

New tests after that review (`TestReview160`): a readable mismatch never reaches Enter; a dialog stops `sessions new --prompt` before anything is typed, even for a folder trusted on record; `--append` is verified against the combined message; the dialog scan finds the permission card and ignores chat text and whole pages; window dialogs are labelled window-level; `--fix` does not take an unrelated existing folder for the session folder; an all-unknown total is null.

Not verified live: the fixes made after the seventh review, `sessions new --prompt` returning a session id (the trust dialog came first), `--file`, and a model-safeguard dialog.
