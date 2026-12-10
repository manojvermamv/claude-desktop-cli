"""Parse Claude Code transcript files (.jsonl) into the conversation the app shows."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from cli_anything.claude_desktop.core.errors import CliError

FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})([^\n`]*)\n(.*?)\n\1\2[ \t]*$", re.S | re.M)
BROWSER_TOOL = re.compile(r"(^|__)Claude_Browser__|claude-in-chrome__")
TODO_TOOLS = ("mcp__ccd_turn__update_plan", "TodoWrite")
PLAN_TOOLS = ("ExitPlanMode",)


def read_records(paths: Iterable[Path]) -> list[dict]:
    out: list[dict] = []
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                for n, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # a line still being written; skip it
                    if isinstance(rec, dict):
                        rec["_line"] = n
                        out.append(rec)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise CliError("unreadable_transcript", f"Could not read {path}: {exc}") from exc
    return out


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict):
                if b.get("type") == "text":
                    parts.append(b.get("text", ""))
                elif b.get("type") == "image":
                    parts.append("[image]")
            elif isinstance(b, str):
                parts.append(b)
        return "\n".join(p for p in parts if p)
    return ""


def _result_text(content: Any) -> str:
    return _text_of(content)


class Conversation:
    """The main thread of one session: prompts, replies, tool calls, in order."""

    def __init__(self, records: list[dict]):
        self.records = records
        self.messages: list[dict] = []
        self.tool_calls: list[dict] = []
        self._build()

    # ------------------------------------------------------------- building
    def _build(self) -> None:
        by_tool_id: dict[str, dict] = {}
        by_msg_id: dict[str, dict] = {}
        for rec in self.records:
            kind = rec.get("type")
            if rec.get("isSidechain"):
                continue
            msg = rec.get("message") if isinstance(rec.get("message"), dict) else None
            if kind == "user" and msg is not None:
                content = msg.get("content")
                if isinstance(content, list):
                    for b in content:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            call = by_tool_id.get(b.get("tool_use_id", ""))
                            if call is not None:
                                call["result"] = _result_text(b.get("content"))
                                call["is_error"] = bool(b.get("is_error"))
                                call["done"] = True
                                call["decision"] = rec.get("permissionDecision")
                                call["result_at"] = rec.get("timestamp")
                text = _text_of(content)
                origin = (rec.get("origin") or {}).get("kind") if isinstance(rec.get("origin"), dict) else rec.get("origin")
                if origin == "peer" and rec["origin"].get("body"):
                    text = str(rec["origin"]["body"])  # a prompt sent by another session; shown as a prompt in the app
                elif not text.strip() or rec.get("isMeta"):
                    continue
                self.messages.append({
                    "role": "user", "uuid": rec.get("uuid"), "timestamp": rec.get("timestamp"),
                    "text": text, "origin": origin or "human", "permission_mode": rec.get("permissionMode"),
                    "attachments": len([b for b in content if isinstance(b, dict) and b.get("type") == "image"]) if isinstance(content, list) else 0,
                    "thinking": [], "tool_calls": [],
                })
            elif kind == "assistant" and msg is not None:
                mid = msg.get("id") or rec.get("uuid")
                entry = by_msg_id.get(mid)
                # blocks of one API message arrive as separate records; merge them unless a
                # user prompt came in between
                if entry is None or (self.messages and self.messages[-1] is not entry and self.messages[-1]["role"] == "user"):
                    entry = {"role": "assistant", "uuid": rec.get("uuid"), "timestamp": rec.get("timestamp"),
                             "text": "", "model": msg.get("model"), "thinking": [], "tool_calls": [],
                             "error": bool(rec.get("isApiErrorMessage")), "aborted": bool(rec.get("isAbortedMidStream")),
                             "stop_reason": None, "uuids": []}
                    by_msg_id[mid] = entry
                    self.messages.append(entry)
                entry["uuids"].append(rec.get("uuid"))
                entry["stop_reason"] = msg.get("stop_reason") or entry["stop_reason"]
                entry["error"] = entry["error"] or bool(rec.get("isApiErrorMessage"))
                entry["aborted"] = entry["aborted"] or bool(rec.get("isAbortedMidStream"))
                for b in msg.get("content") or []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text"):
                        entry["text"] = (entry["text"] + "\n\n" + b["text"]).strip() if entry["text"] else b["text"]
                    elif b.get("type") == "thinking":
                        entry["thinking"].append(b.get("thinking", ""))
                    elif b.get("type") == "tool_use":
                        call = {"id": b.get("id"), "name": b.get("name"), "input": b.get("input") or {},
                                "result": None, "is_error": False, "done": False, "decision": None,
                                "at": rec.get("timestamp"), "result_at": None, "message_uuid": entry["uuid"]}
                        by_tool_id[call["id"]] = call
                        entry["tool_calls"].append(call)
                        self.tool_calls.append(call)
        # drop assistant entries that carry nothing visible
        self.messages = [m for m in self.messages
                         if m["role"] == "user" or m["text"] or m["tool_calls"] or m["thinking"]]
        turn = 0
        for i, m in enumerate(self.messages, 1):
            if m["role"] == "user":
                turn += 1
            m["index"], m["turn"] = i, turn
        for n, c in enumerate(self.tool_calls, 1):
            c["index"] = n

    # ------------------------------------------------------------- queries
    def message(self, ref: str | int) -> dict:
        """Resolve a message by 1-based index, negative index, 'last', 'last-user', 'last-assistant' or uuid."""
        if not self.messages:
            raise CliError("empty_transcript", "This session has no messages yet.")
        s = str(ref)
        if s in ("last", "last-user", "last-assistant"):
            pool = self.messages if s == "last" else [m for m in self.messages if m["role"] == s[5:]]
            if not pool:
                raise CliError("message_not_found", f"No message matches '{s}'.")
            return pool[-1]
        if re.fullmatch(r"-?\d+", s):
            n = int(s)
            idx = n - 1 if n > 0 else len(self.messages) + n
            if n != 0 and 0 <= idx < len(self.messages):
                return self.messages[idx]
            raise CliError("message_not_found", f"Message index {n} is out of range (1..{len(self.messages)}).")
        for m in self.messages:
            if m.get("uuid") == s or s in (m.get("uuids") or []):
                return m
        raise CliError("message_not_found", f"No message matches '{s}'.",
                       hint="Use a 1-based index from 'chat read', or 'last'.")

    def tool_call(self, ref: str | int) -> dict:
        s = str(ref)
        if re.fullmatch(r"-?\d+", s):
            n = int(s)
            idx = n - 1 if n > 0 else len(self.tool_calls) + n
            if n != 0 and 0 <= idx < len(self.tool_calls):
                return self.tool_calls[idx]
        for c in self.tool_calls:
            if c["id"] == s:
                return c
        raise CliError("tool_call_not_found", f"No tool call matches '{s}'.",
                       hint="Use an index or id from 'chat tools'.")

    def pending_tool_calls(self) -> list[dict]:
        """Tool calls from the last assistant message that have no result yet."""
        for m in reversed(self.messages):
            if m["role"] == "assistant":
                return [c for c in m["tool_calls"] if not c["done"]]
            if m["role"] == "user":
                break
        return []

    def code_blocks(self, message: dict | None = None) -> list[dict]:
        out = []
        for m in ([message] if message else self.messages):
            for match in FENCE.finditer(m.get("text") or ""):
                out.append({"index": len(out) + 1, "message_index": m["index"], "role": m["role"],
                            "language": match.group(3).strip(), "code": match.group(4)})
        return out

    def search(self, query: str, *, regex: bool = False, include_tools: bool = False) -> list[dict]:
        try:
            pat = re.compile(query if regex else re.escape(query), re.I)
        except re.error as exc:
            raise CliError("bad_regex", f"Invalid regular expression: {exc}") from exc
        hits = []
        for m in self.messages:
            fields = [("text", m["text"])]
            if include_tools:
                for c in m["tool_calls"]:
                    fields.append((f"tool:{c['name']}:input", json.dumps(c["input"], ensure_ascii=False)))
                    fields.append((f"tool:{c['name']}:result", c["result"] or ""))
            for where, text in fields:
                for mt in pat.finditer(text or ""):
                    a, b = max(0, mt.start() - 60), min(len(text), mt.end() + 60)
                    hits.append({"message_index": m["index"], "role": m["role"], "where": where,
                                 "snippet": text[a:b].replace("\n", " ")})
        return hits

    # ---------------------------------------------- records beside messages
    def of_type(self, kind: str) -> list[dict]:
        return [r for r in self.records if r.get("type") == kind]

    def queue(self) -> dict:
        ops, waiting = [], []
        for r in self.of_type("queue-operation"):
            op = r.get("operation")
            ops.append({"operation": op, "content": r.get("content"), "timestamp": r.get("timestamp"),
                        "reason": r.get("reason")})
            if op == "enqueue":
                waiting.append({"content": r.get("content"), "timestamp": r.get("timestamp")})
            elif op in ("dequeue", "remove", "popAll") and waiting:
                waiting.pop(0) if op != "popAll" else waiting.clear()
        return {"waiting": waiting, "history": ops}

    def usage(self) -> dict:
        """Cost and tokens. Values the files do not hold are null, never 0: null means unknown, not free."""
        states = self.of_type("cost-state")
        cost = (states or [{}])[-1]
        last_ctx = 0
        per_message: dict[str, dict] = {}
        for r in self.records:
            if r.get("type") == "assistant" and not r.get("isSidechain"):
                msg = r.get("message") or {}
                u = msg.get("usage") or {}
                if u:
                    last_ctx = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                    per_message[msg.get("id") or r.get("uuid") or str(len(per_message))] = u  # one API message, several records
        tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0}
        for usage in (cost.get("modelUsage") or {}).values():
            tokens["input"] += usage.get("inputTokens") or 0
            tokens["output"] += usage.get("outputTokens") or 0
            tokens["cache_read"] += usage.get("cacheReadInputTokens") or 0
            tokens["cache_creation"] += usage.get("cacheCreationInputTokens") or 0
        cost_usd, source, note = cost.get("totalCostUSD"), "cost-state", ""
        recorded = bool(states) and (any(tokens.values()) or bool(cost_usd))
        if not recorded:
            cost_usd = None
            if per_message:
                tokens = {"input": sum(u.get("input_tokens") or 0 for u in per_message.values()),
                          "output": sum(u.get("output_tokens") or 0 for u in per_message.values()),
                          "cache_read": sum(u.get("cache_read_input_tokens") or 0 for u in per_message.values()),
                          "cache_creation": sum(u.get("cache_creation_input_tokens") or 0 for u in per_message.values())}
                source = "messages"
                note = ("The session has no cost record, so the cost is unknown (null, not zero). "
                        "Tokens are summed from the replies' own usage figures.")
            else:
                tokens, source = None, None
                note = "The session has no usage record: cost and tokens are unknown (null, not zero)."
        return {"cost_usd": cost_usd, "cost_known": cost_usd is not None, "tokens": tokens, "usage_source": source,
                "context_tokens": last_ctx or None if not recorded else last_ctx,
                "lines_added": cost.get("totalLinesAdded"), "lines_removed": cost.get("totalLinesRemoved"),
                "api_duration_ms": cost.get("totalAPIDuration"), "models": sorted((cost.get("modelUsage") or {}).keys()),
                "note": note}

    def todos(self) -> dict:
        """Latest task list (the list the app pins under a message)."""
        items: list[dict] = []
        intro = ""
        for c in self.tool_calls:
            if c["name"] not in TODO_TOOLS:
                continue
            inp = c["input"]
            if inp.get("items") or inp.get("todos"):
                items = [{"content": i.get("content"), "status": i.get("status", "pending")}
                         for i in (inp.get("items") or inp.get("todos"))]
                intro = inp.get("intro", intro)
            else:
                for n in inp.get("done") or []:
                    if 1 <= n <= len(items):
                        items[n - 1]["status"] = "completed"
                if inp.get("advance"):
                    cur = next((i for i in items if i["status"] == "in_progress"), None)
                    if cur:
                        cur["status"] = "completed"
                    nxt = next((i for i in items if i["status"] == "pending"), None)
                    if nxt:
                        nxt["status"] = "in_progress"
                if inp.get("start") and 1 <= inp["start"] <= len(items):
                    items[inp["start"] - 1]["status"] = "in_progress"
        return {"intro": intro, "items": items,
                "done": sum(1 for i in items if i["status"] == "completed"), "total": len(items)}

    def plan(self) -> dict | None:
        for c in reversed(self.tool_calls):
            if c["name"] in PLAN_TOOLS:
                return {"plan": c["input"].get("plan", ""), "accepted": bool(c["done"] and not c["is_error"]),
                        "at": c["at"]}
        return None

    def commands(self) -> list[dict]:
        out = []
        for c in self.tool_calls:
            if c["name"] in ("Bash", "PowerShell") or c["name"].endswith("run_in_terminal"):
                out.append({"index": len(out) + 1, "tool_index": c["index"], "tool": c["name"],
                            "command": c["input"].get("command", ""), "description": c["input"].get("description", ""),
                            "background": bool(c["input"].get("run_in_background")), "done": c["done"],
                            "is_error": c["is_error"], "at": c["at"], "output": c["result"]})
        return out

    def background(self) -> list[dict]:
        out = []
        for c in self.tool_calls:
            inp = c["input"]
            if c["name"] in ("Agent", "Task", "Workflow"):
                kind = "workflow" if c["name"] == "Workflow" else "subagent"
                out.append({"kind": kind, "tool_index": c["index"], "description": inp.get("description") or inp.get("name") or "",
                            "done": c["done"], "is_error": c["is_error"], "at": c["at"]})
            elif c["name"] == "Bash" and inp.get("run_in_background"):
                out.append({"kind": "command", "tool_index": c["index"], "description": inp.get("description") or inp.get("command", "")[:80],
                            "done": c["done"], "is_error": c["is_error"], "at": c["at"]})
        return out

    def browser(self) -> list[dict]:
        out = []

        def visit(name: str, inp: dict, c: dict) -> None:
            short = name.split("__")[-1]
            url = inp.get("url") if isinstance(inp, dict) else None
            out.append({"index": len(out) + 1, "tool_index": c["index"], "action": inp.get("action") or short if short == "computer" else short,
                        "url": url, "at": c["at"], "done": c["done"], "is_error": c["is_error"]})

        for c in self.tool_calls:
            if not BROWSER_TOOL.search(c["name"] or ""):
                continue
            if c["name"].endswith("browser_batch"):
                for step in c["input"].get("actions") or []:
                    visit(step.get("name", "?"), step.get("input") or {}, c)
            else:
                visit(c["name"], c["input"], c)
        return out

    def artifacts(self) -> list[dict]:
        return [{"tool_index": c["index"], "tool": c["name"].split("__")[-1], "title": c["input"].get("title"),
                 "at": c["at"], "done": c["done"]}
                for c in self.tool_calls if "claude-artifacts__publish" in c["name"] or "claude-artifacts__edit" in c["name"]]

    def titles(self) -> list[str]:
        out: list[str] = []
        for r in self.of_type("custom-title"):
            t = r.get("customTitle")
            if t and (not out or out[-1] != t):
                out.append(t)
        return out

    def checkpoints(self) -> list[dict]:
        return [{"message_id": r.get("messageId"), "files": len((r.get("snapshot") or {}).get("trackedFileBackups") or {}),
                 "at": (r.get("snapshot") or {}).get("timestamp")}
                for r in self.of_type("file-history-snapshot") if not r.get("isSnapshotUpdate")]


def public_message(m: dict, *, verbose: bool = False, thinking: bool = False, max_chars: int = 0) -> dict:
    """The JSON shape of one message. Same on every OS."""
    text = m["text"]
    truncated = bool(max_chars and len(text) > max_chars)
    out = {"index": m["index"], "turn": m["turn"], "role": m["role"], "uuid": m.get("uuid"),
           "timestamp": m.get("timestamp"), "text": text[:max_chars] if truncated else text,
           "truncated": truncated,
           "tool_calls": [public_tool(c, full=verbose) for c in m["tool_calls"]],
           "thinking_blocks": len(m["thinking"])}
    if m["role"] == "user":
        out["origin"] = m.get("origin")
    else:
        out["model"] = m.get("model")
        out["error"] = m.get("error", False)
        out["aborted"] = m.get("aborted", False)
    if thinking or verbose:
        out["thinking"] = m["thinking"]
    return out


def public_tool(c: dict, *, full: bool = False, max_chars: int = 0) -> dict:
    out = {"index": c.get("index"), "id": c["id"], "name": c["name"], "done": c["done"],
           "is_error": c["is_error"], "at": c["at"], "summary": tool_summary(c)}
    if full:
        result = c["result"]
        if max_chars and result and len(result) > max_chars:
            result = result[:max_chars]
        out.update({"input": c["input"], "result": result, "decision": c["decision"], "result_at": c["result_at"]})
    return out


def tool_summary(c: dict) -> str:
    inp = c["input"] if isinstance(c["input"], dict) else {}
    for key in ("description", "command", "file_path", "path", "url", "pattern", "query", "prompt", "title", "skill"):
        if inp.get(key):
            return str(inp[key]).strip().splitlines()[0][:120]
    return ""


def render_markdown(conv: Conversation, title: str = "", *, tools: bool = True, thinking: bool = False) -> str:
    lines = [f"# {title or 'Claude Code session'}", ""]
    for m in conv.messages:
        lines.append(f"## {'You' if m['role'] == 'user' else 'Claude'} ({m['index']})")
        lines.append("")
        if thinking:
            for t in m["thinking"]:
                lines += ["> " + ln for ln in t.splitlines()] + [""]
        if m["text"]:
            lines += [m["text"], ""]
        if tools:
            for c in m["tool_calls"]:
                state = "error" if c["is_error"] else ("done" if c["done"] else "pending")
                lines += [f"- Tool `{c['name']}` ({state}): {tool_summary(c)}"]
            if m["tool_calls"]:
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_text(m: dict) -> str:
    return m["text"]
