"""Platform layer: every OS-specific decision lives behind ``PlatformBackend``.

Nothing outside ``cli_anything.claude_desktop.plat`` may hard-code a path,
a modifier key, a launcher command or a clipboard tool.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

from cli_anything.claude_desktop.core.errors import CliError

# Environment overrides (used by tests and by unusual installs).
ENV_DATA_DIR = "CLAUDE_DESKTOP_DATA_DIR"
ENV_LOGS_DIR = "CLAUDE_DESKTOP_LOGS_DIR"
ENV_CLAUDE_HOME = "CLAUDE_CONFIG_DIR"  # same variable Claude Code itself honours
ENV_UI_DRY_RUN = "CLI_ANYTHING_CLAUDE_DESKTOP_DRY_RUN"
ENV_SKIP_FOCUS_CHECK = "CLI_ANYTHING_CLAUDE_DESKTOP_SKIP_FOCUS_CHECK"

APP_NAME = "Claude"
DOWNLOAD_URL = "https://claude.com/download"


def run(cmd: Sequence[str], *, input_text: str | None = None, timeout: float = 30,
        cwd: str | os.PathLike | None = None) -> subprocess.CompletedProcess:
    """subprocess.run without a shell, UTF-8 in and out, never raising on exit code."""
    return subprocess.run(
        list(cmd), input=input_text, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, cwd=str(cwd) if cwd else None, shell=False,
    )


class PlatformBackend:
    """Base class. Subclasses fill in the OS-specific pieces."""

    name = "unknown"          # "macos" | "windows" | "linux"
    display_name = "Unknown OS"
    primary_modifier = "ctrl"  # the key that stands in for macOS Cmd
    official_build = True
    official_build_note = ""
    ui_permission_note = ""

    # ---------------------------------------------------------------- paths
    def home(self) -> Path:
        return Path.home()

    def data_dir_candidates(self) -> list[Path]:
        raise NotImplementedError

    def logs_dir_candidates(self) -> list[Path]:
        raise NotImplementedError

    def app_install_candidates(self) -> list[Path]:
        raise NotImplementedError

    def data_dir(self) -> Path:
        override = os.environ.get(ENV_DATA_DIR)
        if override:
            return Path(override).expanduser()
        cands = self.data_dir_candidates()
        for c in cands:
            if c.is_dir():
                return c
        return cands[0]

    def logs_dir(self) -> Path:
        override = os.environ.get(ENV_LOGS_DIR)
        if override:
            return Path(override).expanduser()
        cands = self.logs_dir_candidates()
        for c in cands:
            if c.is_dir():
                return c
        return cands[0]

    def claude_home(self) -> Path:
        override = os.environ.get(ENV_CLAUDE_HOME)
        if override:
            return Path(override).expanduser()
        return self.home() / ".claude"

    def state_dir(self) -> Path:
        """Where this CLI keeps its own small state file (never inside the app's data)."""
        override = os.environ.get("CLI_ANYTHING_CLAUDE_DESKTOP_STATE_DIR")
        if override:
            return Path(override).expanduser()
        return self.home() / ".cli-anything" / "claude-desktop"

    # ------------------------------------------------------------------ app
    def app_path(self) -> Path | None:
        for c in self.app_install_candidates():
            if c.exists():
                return c
        return None

    def is_app_installed(self) -> bool:
        return self.app_path() is not None

    def require_app(self) -> Path:
        path = self.app_path()
        if path is None:
            raise CliError(
                "app_not_installed",
                f"Claude Desktop was not found on {self.display_name}.",
                hint=f"Install it from {DOWNLOAD_URL}. {self.official_build_note}".strip(),
                os_name=self.name,
            )
        return path

    def app_version(self) -> str | None:
        return None

    def is_app_running(self) -> bool:
        raise NotImplementedError

    def launch_app(self) -> None:
        raise NotImplementedError

    def focus_app(self) -> None:
        raise NotImplementedError

    def open_url(self, url: str) -> None:
        raise NotImplementedError

    def open_path(self, path: Path) -> None:
        raise NotImplementedError

    def reveal_path(self, path: Path) -> None:
        raise NotImplementedError

    def open_in_editor(self, path: Path, editor: str | None = None, line: int | None = None) -> str:
        """Open a file in a code editor if one is on PATH, else the OS default app."""
        for exe in ([editor] if editor else ["code", "cursor", "zed"]):
            found = shutil.which(exe) if exe else None
            if found:
                target = f"{path}:{line}" if line and exe in ("code", "cursor") else str(path)
                args = [found, "--goto", target] if exe in ("code", "cursor") else [found, str(path)]
                subprocess.Popen(args, shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return exe
        if editor:
            raise CliError("editor_not_found", f"Editor '{editor}' is not on PATH.", os_name=self.name)
        self.open_path(path)
        return "default"

    # ------------------------------------------------------------ clipboard
    def _clipboard_commands(self) -> tuple[list[list[str]], list[list[str]]]:
        """(copy commands, paste commands) to try in order."""
        raise NotImplementedError

    def clipboard_set(self, text: str) -> str:
        copy_cmds, _ = self._clipboard_commands()
        for cmd in copy_cmds:
            if shutil.which(cmd[0]):
                proc = run(cmd, input_text=self.clipboard_encode(text))
                if proc.returncode == 0:
                    return cmd[0]
        try:
            import pyperclip  # optional
            pyperclip.copy(text)
            return "pyperclip"
        except Exception:
            pass
        raise CliError(
            "clipboard_unavailable",
            f"No clipboard tool is available on {self.display_name}.",
            hint=self.clipboard_hint(), os_name=self.name,
        )

    def clipboard_get(self) -> str:
        _, paste_cmds = self._clipboard_commands()
        for cmd in paste_cmds:
            if shutil.which(cmd[0]):
                proc = run(cmd)
                if proc.returncode == 0:
                    return self.clipboard_decode(proc.stdout)
        try:
            import pyperclip  # optional
            return pyperclip.paste()
        except Exception:
            pass
        raise CliError(
            "clipboard_unavailable",
            f"No clipboard tool is available on {self.display_name}.",
            hint=self.clipboard_hint(), os_name=self.name,
        )

    def clipboard_encode(self, text: str) -> str:
        return text

    def clipboard_decode(self, text: str) -> str:
        return text.replace("\r\n", "\n")

    def clipboard_hint(self) -> str:
        return "Install the optional extra: pip install 'cli-anything-claude-desktop[ui]'"

    # -------------------------------------------------------- UI automation
    def ui_unsupported_reason(self) -> str | None:
        """Return a reason string when synthetic input cannot work on this OS/session."""
        return None

    def translate_combo(self, combo: str) -> str:
        """Translate a macOS-notation combo ("cmd+shift+d") to this OS."""
        out = []
        keys = [k.strip().lower() for k in combo.split("+")]
        has_cmd, has_opt, has_ctrl = "cmd" in keys, "option" in keys, "ctrl" in keys
        for k in keys:
            if self.name == "macos":
                out.append(k)
            elif k == "cmd":
                # docs: Cmd -> Ctrl, Cmd+Option -> Alt, Cmd+Ctrl -> Ctrl+Alt
                if has_opt:
                    continue
                out.append("ctrl")
            elif k == "option":
                out.append("alt")
            elif k == "ctrl" and has_cmd:
                out.append("alt")
            else:
                out.append(k)
        seen: list[str] = []
        for k in out:
            if k not in seen:
                seen.append(k)
        return "+".join(seen)

    def _pyautogui(self):
        reason = self.ui_unsupported_reason()
        if reason:
            raise CliError("ui_unsupported", f"UI automation is not supported on {self.display_name}: {reason}",
                           os_name=self.name)
        try:
            import pyautogui  # type: ignore
        except Exception as exc:  # ImportError, or no display
            raise CliError(
                "ui_backend_missing",
                f"UI automation backend could not be loaded on {self.display_name}: {exc}",
                hint="pip install 'cli-anything-claude-desktop[ui]'. " + self.ui_permission_note,
                os_name=self.name,
            ) from exc
        pyautogui.PAUSE = 0.05
        return pyautogui

    _KEY_NAMES = {"cmd": "command", "esc": "escape", "return": "enter", "`": "`"}

    def ui_permission_status(self) -> dict:
        """Whether this process may send synthetic input. granted: True, False, or None (cannot tell)."""
        return {"granted": None, "detail": f"not checked on {self.display_name}"}

    def frontmost_is_claude(self) -> bool | None:
        """True / False when the OS can say whether Claude Desktop is the frontmost app, else None."""
        return None

    def focused_role(self) -> str | None:
        """Role of the control that has keyboard focus, when this OS can tell. None means unknown."""
        return self.focused_context().get("role")

    def focused_context(self) -> dict:
        """{"role", "page_url", "page_urls", "value"} of the focused control; empty where the OS cannot tell."""
        return {"role": None, "page_url": None, "page_urls": [], "value": None}

    def window_nodes(self, max_nodes: int = 12000, max_depth: int = 80) -> list[dict] | None:
        """The app window's accessibility tree as a flat list; None where this OS cannot give it."""
        return None

    def failsafe_tripped(self) -> bool:
        """True when the input library would abort right now (mouse pointer in a screen corner)."""
        try:
            gui = self._pyautogui()
            return bool(gui.FAILSAFE) and tuple(gui.position()) in gui.FAILSAFE_POINTS
        except Exception:
            return False

    def screen_capture_status(self) -> dict:
        return {"granted": None, "detail": f"not checked on {self.display_name}"}

    def screenshot_window(self, path: Path) -> dict:
        """Save a picture to `path`. Without a per-window route this is the whole screen."""
        self.require_app()
        gui = self._pyautogui()
        try:
            gui.screenshot(str(path))
        except Exception as exc:
            raise CliError("screenshot_failed", f"Could not take a screenshot on {self.display_name}: {type(exc).__name__}: {exc}",
                           hint="pip install 'cli-anything-claude-desktop[ui]' (needs Pillow; on Linux also scrot or gnome-screenshot).",
                           os_name=self.name) from exc
        return {"scope": "screen", "window_id": None, "window_title": None, "bounds": None, "tool": "pyautogui",
                "screen_recording_granted": None}

    def permission_holder(self) -> dict:
        import sys
        return {"python": sys.executable, "process_chain": [], "likely_holder": None,
                "note": f"{self.display_name} has no per-program input grant to look up."}

    def request_ui_permission(self) -> dict:
        return {"requested": False, "granted": self.ui_permission_status().get("granted"),
                "detail": f"{self.display_name} has no permission prompt to request"}

    def open_permission_settings(self, which: str = "accessibility") -> str:
        raise CliError("not_supported", f"There is no permission settings pane to open on {self.display_name}.",
                       os_name=self.name)

    def _ui_error(self, exc: Exception) -> CliError:
        """Turn an exception from the input library into a coded error (keeps the JSON envelope)."""
        if type(exc).__name__ == "FailSafeException":
            return CliError(
                "ui_failsafe",
                "UI automation was aborted by the fail-safe: the mouse pointer is in a screen corner. Nothing more was sent.",
                hint="Move the pointer away from the screen corners and run the command again.", os_name=self.name)
        return CliError("ui_send_failed", f"Sending input failed on {self.display_name}: {type(exc).__name__}: {exc}",
                        hint=self.ui_permission_note, os_name=self.name)

    def send_keys(self, combo: str) -> None:
        """Press one combo given in this OS's notation (already translated)."""
        gui = self._pyautogui()
        keys = [self._KEY_NAMES.get(k, k) for k in combo.split("+")]
        try:
            gui.hotkey(*keys)
        except CliError:
            raise
        except Exception as exc:  # FailSafeException and anything else the input library raises
            raise self._ui_error(exc) from exc

    def paste_text(self, text: str) -> None:
        """Type text by placing it on the clipboard and pasting (layout-independent)."""
        self.clipboard_set(text)
        self.send_keys(f"{self.primary_modifier}+v" if self.name != "macos" else "cmd+v")

    # ----------------------------------------------------------------- text
    def normalize_newlines(self, text: str) -> str:
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def describe(self) -> dict:
        return {
            "os": self.name,
            "os_display": self.display_name,
            "official_build": self.official_build,
            "official_build_note": self.official_build_note,
            "primary_modifier": self.primary_modifier,
            "data_dir": str(self.data_dir()),
            "data_dir_exists": self.data_dir().is_dir(),
            "claude_home": str(self.claude_home()),
            "claude_home_exists": self.claude_home().is_dir(),
            "logs_dir": str(self.logs_dir()),
            "app_path": str(self.app_path()) if self.app_path() else None,
            "app_installed": self.is_app_installed(),
            "ui_unsupported_reason": self.ui_unsupported_reason(),
            "ui_permission_note": self.ui_permission_note,
        }
