"""One error type for the whole CLI, so every failure has the same JSON shape."""

from __future__ import annotations


class CliError(Exception):
    """A failure the user or agent can act on.

    code     - stable machine-readable identifier (snake_case)
    message  - one clear sentence
    hint     - what to do next (optional)
    os_name  - the OS the failure applies to (filled in by the CLI when omitted)
    """

    def __init__(self, code: str, message: str, *, hint: str = "", os_name: str = "",
                 exit_code: int = 1, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.os_name = os_name
        self.exit_code = exit_code
        self.details = details or {}

    def to_dict(self) -> dict:
        out = {"code": self.code, "message": self.message, "os": self.os_name}
        if self.hint:
            out["hint"] = self.hint
        if self.details:
            out["details"] = self.details
        return out


def not_automatable(action: str, reason: str, manual: str) -> CliError:
    """Error for actions that exist in the app but have no automatable route."""
    return CliError(
        "not_automatable",
        f"'{action}' cannot be automated: {reason}",
        hint=f"Do it in the app: {manual}",
        exit_code=3,
    )


def human_only(action: str, manual: str) -> CliError:
    """Error for permission decisions that are deliberately left to a person."""
    return CliError(
        "human_decision_required",
        f"'{action}' is a permission decision and is left to a person on purpose.",
        hint=f"Decide in the app: {manual}",
        exit_code=4,
    )
