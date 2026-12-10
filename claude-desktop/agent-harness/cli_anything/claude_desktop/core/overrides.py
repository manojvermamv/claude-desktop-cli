"""Adjustments that keep the CLI working after an app update, without changing its code.

Stored in the CLI's own state folder (``overrides.json``), never in the app's data:
  shortcuts          {"toggle-diff": "cmd+shift+g"}       a shortcut the app moved to another key
  record_fields      {"cliSessionId": ["cliSession"]}     a session-record field the app renamed
  message_box_names  ["message"]                          a new accessibility name for the message box
"""

from __future__ import annotations

import json
from pathlib import Path

from cli_anything.claude_desktop.core.session import _locked_save_json
from cli_anything.claude_desktop.plat import get_backend

KEYS = {"shortcuts": dict, "record_fields": dict, "message_box_names": list}


def path() -> Path:
    return get_backend().state_dir() / "overrides.json"


def load() -> dict:
    out = {k: t() for k, t in KEYS.items()}
    try:
        with open(path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return out
    if isinstance(data, dict):
        for k, t in KEYS.items():
            if isinstance(data.get(k), t):
                out[k] = data[k]
    return out


def save(data: dict) -> None:
    _locked_save_json(path(), {k: data.get(k, t()) for k, t in KEYS.items()}, indent=2)


def any_set() -> bool:
    return any(load().values())


def set_shortcut(name: str, combo: str | None) -> dict:
    data = load()
    if combo is None:
        data["shortcuts"].pop(name, None)
    else:
        data["shortcuts"][name] = combo
    save(data)
    return data


def add_record_alias(field: str, alias: str) -> None:
    data = load()
    names = data["record_fields"].setdefault(field, [])
    if alias not in names:
        names.append(alias)
    save(data)


def add_message_box_name(name: str) -> None:
    data = load()
    if name.lower() not in [n.lower() for n in data["message_box_names"]]:
        data["message_box_names"].append(name)
    save(data)


def reset() -> None:
    try:
        path().unlink()
    except OSError:
        pass
