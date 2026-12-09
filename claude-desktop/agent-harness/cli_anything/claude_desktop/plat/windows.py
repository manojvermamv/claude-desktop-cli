"""Windows backend."""

from __future__ import annotations

import os
from pathlib import Path

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat.base import PlatformBackend, run

STORE_PACKAGE = "Claude_pzs8sxrjxfjjc"


class WindowsBackend(PlatformBackend):
    name = "windows"
    display_name = "Windows"
    primary_modifier = "ctrl"
    official_build_note = "Official builds: x64, ARM64 and Microsoft Store."
    ui_permission_note = (
        "Windows: no extra permission is needed, but input cannot be sent to a window running "
        "with higher privileges than this process."
    )

    def _env_path(self, var: str, *fallback: str) -> Path:
        value = os.environ.get(var)
        return Path(value) if value else self.home().joinpath(*fallback)

    def data_dir_candidates(self) -> list[Path]:
        appdata = self._env_path("APPDATA", "AppData", "Roaming")
        local = self._env_path("LOCALAPPDATA", "AppData", "Local")
        return [
            appdata / "Claude",
            local / "Packages" / STORE_PACKAGE / "LocalCache" / "Roaming" / "Claude",
            local / "Claude-Data",
        ]

    def logs_dir_candidates(self) -> list[Path]:
        return [d / "logs" for d in self.data_dir_candidates()]

    def app_install_candidates(self) -> list[Path]:
        local = self._env_path("LOCALAPPDATA", "AppData", "Local")
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        return [
            local / "AnthropicClaude" / "claude.exe",
            local / "Programs" / "Claude" / "Claude.exe",
            program_files / "Claude" / "Claude.exe",
            local / "Packages" / STORE_PACKAGE,
        ]

    def is_app_running(self) -> bool:
        proc = run(["tasklist", "/FI", "IMAGENAME eq claude.exe", "/NH"])
        return proc.returncode == 0 and "claude.exe" in proc.stdout.lower()

    def launch_app(self) -> None:
        app = self.require_app()
        try:
            if app.is_dir():  # Store package: start through its protocol handler
                os.startfile("claude://")  # type: ignore[attr-defined]
            else:
                os.startfile(str(app))  # type: ignore[attr-defined]
        except OSError as exc:
            raise CliError("launch_failed", f"Could not launch Claude Desktop: {exc}", os_name=self.name) from exc

    def focus_app(self) -> None:
        self.launch_app()  # single-instance app: starting it again raises the window

    def open_url(self, url: str) -> None:
        try:
            os.startfile(url)  # type: ignore[attr-defined]
        except OSError as exc:
            raise CliError("open_failed", f"Could not open {url}: {exc}", os_name=self.name) from exc

    def open_path(self, path: Path) -> None:
        os.startfile(str(path))  # type: ignore[attr-defined]

    def reveal_path(self, path: Path) -> None:
        run(["explorer", f"/select,{path}"])

    def _clipboard_commands(self):
        ps = ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
        return (
            [ps + ["$input | Set-Clipboard"], ["clip"]],
            [ps + ["Get-Clipboard -Raw"]],
        )

    def clipboard_encode(self, text: str) -> str:
        return text.replace("\r\n", "\n").replace("\n", "\r\n")

    def clipboard_decode(self, text: str) -> str:
        text = text.replace("\r\n", "\n")
        return text[:-1] if text.endswith("\n") else text  # PowerShell appends a newline
