"""macOS backend."""

from __future__ import annotations

import plistlib
from pathlib import Path

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat.base import APP_NAME, PlatformBackend, run

BUNDLE_ID = "com.anthropic.claudefordesktop"


class MacOSBackend(PlatformBackend):
    name = "macos"
    display_name = "macOS"
    primary_modifier = "cmd"
    official_build_note = "Official universal build (Intel and Apple Silicon)."
    ui_permission_note = (
        "macOS: grant the terminal (or Python) Accessibility permission in System Settings > "
        "Privacy & Security > Accessibility; Screen Recording is needed only for screenshots."
    )

    def data_dir_candidates(self) -> list[Path]:
        return [self.home() / "Library" / "Application Support" / "Claude"]

    def logs_dir_candidates(self) -> list[Path]:
        return [self.home() / "Library" / "Logs" / "Claude"]

    def app_install_candidates(self) -> list[Path]:
        return [Path("/Applications/Claude.app"), self.home() / "Applications" / "Claude.app"]

    def app_version(self) -> str | None:
        app = self.app_path()
        if not app:
            return None
        try:
            with open(app / "Contents" / "Info.plist", "rb") as fh:
                return plistlib.load(fh).get("CFBundleShortVersionString")
        except OSError:
            return None

    def is_app_running(self) -> bool:
        return run(["pgrep", "-x", APP_NAME]).returncode == 0

    def launch_app(self) -> None:
        self.require_app()
        proc = run(["open", "-b", BUNDLE_ID])
        if proc.returncode != 0:
            raise CliError("launch_failed", f"Could not launch Claude Desktop: {proc.stderr.strip()}", os_name=self.name)

    def focus_app(self) -> None:
        self.launch_app()  # `open -b` activates a running app

    def open_url(self, url: str) -> None:
        proc = run(["open", url])
        if proc.returncode != 0:
            raise CliError("open_failed", f"Could not open {url}: {proc.stderr.strip()}", os_name=self.name)

    def open_path(self, path: Path) -> None:
        run(["open", str(path)])

    def reveal_path(self, path: Path) -> None:
        run(["open", "-R", str(path)])

    def _clipboard_commands(self):
        return [["pbcopy"]], [["pbpaste"]]
