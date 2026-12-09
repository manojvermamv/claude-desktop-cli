"""Runtime OS detection. ``get_backend()`` is the only entry point other code uses."""

from __future__ import annotations

import os
import sys

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat.base import PlatformBackend

ENV_FORCE_PLATFORM = "CLI_ANYTHING_CLAUDE_DESKTOP_PLATFORM"
_backend: PlatformBackend | None = None


def detect_os_name() -> str:
    forced = os.environ.get(ENV_FORCE_PLATFORM, "").strip().lower()
    if forced:
        return forced
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win") or sys.platform == "cygwin":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def make_backend(name: str) -> PlatformBackend:
    if name == "macos":
        from cli_anything.claude_desktop.plat.macos import MacOSBackend
        return MacOSBackend()
    if name == "windows":
        from cli_anything.claude_desktop.plat.windows import WindowsBackend
        return WindowsBackend()
    if name == "linux":
        from cli_anything.claude_desktop.plat.linux import LinuxBackend
        return LinuxBackend()
    raise CliError("unsupported_os", f"Operating system '{name}' is not supported.",
                   hint="Supported: macos, windows, linux.", os_name=name)


def get_backend(refresh: bool = False) -> PlatformBackend:
    global _backend
    name = detect_os_name()
    if _backend is None or refresh or _backend.name != name:
        _backend = make_backend(name)
    return _backend
