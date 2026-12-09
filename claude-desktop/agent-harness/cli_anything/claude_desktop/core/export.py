"""Export pipeline: turn a real session transcript into files (Markdown, JSON, text, zip)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from cli_anything.claude_desktop.core import store, transcript
from cli_anything.claude_desktop.core.errors import CliError

EXPORT_PRESETS = {
    "markdown": {"ext": ".md", "description": "Readable transcript with tool-call summaries"},
    "text": {"ext": ".txt", "description": "Prompts and replies only, plain text"},
    "json": {"ext": ".json", "description": "Structured messages, tool calls with inputs and results"},
    "zip": {"ext": ".zip", "description": "Raw transcript files, subagent transcripts and session metadata"},
}


def render(rec: dict, fmt: str = "markdown", *, tools: bool = True, thinking: bool = False) -> str:
    """Render a session's conversation as a string (markdown, text or json)."""
    conv = transcript.Conversation(transcript.read_records(store.session_transcripts(rec)))
    title = rec.get("title") or rec.get("sessionId", "")
    if fmt == "markdown":
        return transcript.render_markdown(conv, title, tools=tools, thinking=thinking)
    if fmt == "text":
        blocks = [f"{'You' if m['role'] == 'user' else 'Claude'}:\n{m['text']}" for m in conv.messages if m["text"]]
        return "\n\n".join(blocks) + "\n"
    if fmt == "json":
        payload = {"session": store.session_detail(rec),
                   "messages": [transcript.public_message(m, verbose=True) for m in conv.messages]}
        return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    raise CliError("bad_format", f"Unknown export format '{fmt}'.", hint="One of: " + ", ".join(EXPORT_PRESETS))


def export(rec: dict, output: Path, fmt: str = "markdown", *, overwrite: bool = False,
           tools: bool = True, thinking: bool = False) -> dict:
    """Write the export to disk and return a verified result record."""
    if fmt not in EXPORT_PRESETS:
        raise CliError("bad_format", f"Unknown export format '{fmt}'.", hint="One of: " + ", ".join(EXPORT_PRESETS))
    output = Path(output).expanduser()
    if output.is_dir():
        output = output / f"{rec['sessionId']}{EXPORT_PRESETS[fmt]['ext']}"
    if output.exists() and not overwrite:
        raise CliError("file_exists", f"{output} already exists.", hint="Pass --overwrite to replace it.")
    output.parent.mkdir(parents=True, exist_ok=True)
    paths = store.session_transcripts(rec)
    if not paths:
        raise CliError("no_transcript", "This session has no transcript on disk yet.")
    if fmt == "zip":
        meta = {k: v for k, v in rec.items() if k not in ("promptAppendSnapshot", "_file")}
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("session.json", json.dumps(meta, indent=2, ensure_ascii=False))
            for p in paths:
                zf.write(p, f"transcript/{p.name}")
                sub = p.with_suffix("") / "subagents"
                if sub.is_dir():
                    for s in sorted(sub.glob("*.jsonl")):
                        zf.write(s, f"subagents/{s.name}")
        with zipfile.ZipFile(output) as zf:
            members = zf.namelist()
        return {"output": str(output), "format": fmt, "file_size": output.stat().st_size, "members": members}
    text = render(rec, fmt, tools=tools, thinking=thinking)
    # newline="\n": identical bytes on every OS
    with open(output, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    conv = transcript.Conversation(transcript.read_records(paths))
    return {"output": str(output), "format": fmt, "file_size": output.stat().st_size,
            "messages": len(conv.messages), "method": "transcript-files"}
