"""Linux backend (X11 and Wayland)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat.base import PlatformBackend, run


class LinuxBackend(PlatformBackend):
    name = "linux"
    display_name = "Linux"
    primary_modifier = "ctrl"
    official_build_note = (
        "Claude Desktop for Linux is a beta (apt/.deb for Ubuntu and Debian, x64 and arm64). "
        "Computer use and dictation are not available in it."
    )
    ui_permission_note = (
        "Linux: synthetic input needs an X11 session (DISPLAY set). On Wayland most compositors "
        "block it; run the app under XWayland or use the file-based commands."
    )

    def _xdg(self, var: str, *fallback: str) -> Path:
        value = os.environ.get(var)
        return Path(value) if value else self.home().joinpath(*fallback)

    def data_dir_candidates(self) -> list[Path]:
        return [self._xdg("XDG_CONFIG_HOME", ".config") / "Claude"]

    def logs_dir_candidates(self) -> list[Path]:
        return [self._xdg("XDG_CONFIG_HOME", ".config") / "Claude" / "logs",
                self._xdg("XDG_STATE_HOME", ".local", "state") / "Claude" / "logs"]

    def app_install_candidates(self) -> list[Path]:
        cands = [Path("/usr/bin/claude-desktop"), Path("/opt/Claude/claude-desktop"),
                 Path("/usr/share/applications/claude-desktop.desktop")]
        found = shutil.which("claude-desktop")
        return ([Path(found)] if found else []) + cands

    def is_app_running(self) -> bool:
        return run(["pgrep", "-f", "claude-desktop"]).returncode == 0 if shutil.which("pgrep") else False

    def launch_app(self) -> None:
        app = self.require_app()
        import subprocess
        if app.suffix == ".desktop":
            if not shutil.which("gtk-launch"):
                raise CliError("launch_failed", "gtk-launch is needed to start the .desktop entry.", os_name=self.name)
            run(["gtk-launch", app.stem])
        else:
            subprocess.Popen([str(app)], shell=False, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)

    def focus_app(self) -> None:
        if shutil.which("wmctrl"):
            if run(["wmctrl", "-x", "-a", "claude"]).returncode == 0:
                return
        self.launch_app()

    def open_url(self, url: str) -> None:
        if not shutil.which("xdg-open"):
            raise CliError("open_failed", "xdg-open is not installed, so links cannot be opened.",
                           hint="Install xdg-utils.", os_name=self.name)
        proc = run(["xdg-open", url])
        if proc.returncode != 0:
            raise CliError("open_failed", f"Could not open {url}: {proc.stderr.strip()}", os_name=self.name)

    def open_path(self, path: Path) -> None:
        self.open_url(str(path))

    def reveal_path(self, path: Path) -> None:
        self.open_url(str(path if path.is_dir() else path.parent))

    def _is_wayland(self) -> bool:
        return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"

    def _clipboard_commands(self):
        if self._is_wayland():
            return ([["wl-copy"], ["xclip", "-selection", "clipboard"]],
                    [["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"]])
        return ([["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]],
                [["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]])

    def clipboard_hint(self) -> str:
        return "Install wl-clipboard (Wayland) or xclip / xsel (X11)."

    def ui_unsupported_reason(self) -> str | None:
        if self._is_wayland() and not os.environ.get("DISPLAY"):
            return "this is a Wayland session without XWayland, and Wayland blocks synthetic input"
        if not os.environ.get("DISPLAY") and not self._is_wayland():
            return "no display is available (DISPLAY is not set)"
        return None
