"""Backend entry point: finds and talks to the real Claude Desktop app.

All OS-specific work is delegated to the platform layer (``cli_anything.claude_desktop.plat``).
"""

from __future__ import annotations

from pathlib import Path

from cli_anything.claude_desktop.plat import get_backend


def find_claude_desktop() -> Path:
    """Return the installed app's path, or raise CliError with install instructions."""
    return get_backend().require_app()


def app_status() -> dict:
    backend = get_backend()
    return {"installed": backend.is_app_installed(), "version": backend.app_version(),
            "running": backend.is_app_running() if backend.is_app_installed() else False,
            "method": f"platform-backend:{backend.name}"}


def open_session(session_id: str) -> dict:
    """Open a session in the real app through its deep link."""
    backend = get_backend()
    backend.require_app()
    url = f"claude://claude.ai/epitaxy/{session_id}"
    backend.open_url(url)
    return {"opened": url, "method": "deep-link"}
